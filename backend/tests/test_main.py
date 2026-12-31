import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
from vision import VisionResult

client = TestClient(main.app)

MP4_HEADER = b"\x00\x00\x00\x18ftypisom"
AVI_HEADER = b"RIFF\x24\x00\x00\x00AVI "
WEBM_HEADER = b"\x1a\x45\xdf\xa3"
PNG_HEADER = b"\x89PNG\r\n\x1a\n"
MP4_PAYLOAD = MP4_HEADER + b"minimal test payload"
AVI_PAYLOAD = AVI_HEADER + b"minimal test payload"


def test_health_includes_release_version():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "videoprompt-api",
        "version": "0.6.0",
    }


def test_config_exposes_upload_limit():
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json() == {"maxUploadBytes": main.MAX_UPLOAD_BYTES, "visionEnabled": False}


def test_rejects_unsupported_extension():
    response = client.post(
        "/api/analyze",
        files={"file": ("notes.txt", b"not a video", "text/plain")},
    )
    assert response.status_code == 400
    assert "仅支持" in response.json()["detail"]


def test_rejects_fake_video_with_supported_extension():
    response = client.post(
        "/api/analyze",
        files={"file": ("fake.mp4", b"not a video", "video/mp4")},
    )
    assert response.status_code == 400
    assert "文件内容不是有效的" in response.json()["detail"]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_recognizes_supported_image_headers():
    assert main.has_supported_image_signature(b"\xff\xd8\xff" + b"\x00" * 9, ".jpg")
    assert main.has_supported_image_signature(PNG_HEADER + b"\x00" * 9, ".png")
    assert main.has_supported_image_signature(b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 4, ".webp")
    assert not main.has_supported_image_signature(b"not an image", ".png")


def test_recognizes_supported_video_headers():
    assert main.has_supported_video_signature(MP4_PAYLOAD)
    assert main.has_supported_video_signature(AVI_PAYLOAD)
    assert main.has_supported_video_signature(WEBM_HEADER + b"\x00" * 9)
    assert not main.has_supported_video_signature(b"not a video")


def test_analyze_image_returns_structured_result_without_external_vision(monkeypatch):
    monkeypatch.setattr(main, "probe_image", lambda _path: {"width": 1280, "height": 720})
    monkeypatch.setattr(main, "describe_image", lambda _path: {"status": "disabled", "model": ""})

    response = client.post(
        "/api/analyze-image",
        files={"file": ("reference.png", PNG_HEADER + b"minimal image payload", "image/png")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mediaType"] == "image"
    assert payload["metadata"]["width"] == 1280
    assert payload["analysis"]["descriptionSource"] == "template"
    assert payload["shots"][0]["time"] == "单帧画面"
    assert payload["structured"]["negativePrompt"]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_analyze_image_uses_vision_fields_and_cleans_upload(monkeypatch):
    monkeypatch.setattr(main, "probe_image", lambda _path: {"width": 640, "height": 480})
    monkeypatch.setattr(
        main,
        "describe_image",
        lambda _path: {
            "status": "ok",
            "model": "vision-test",
            "title": "雨夜街景",
            "description": "一位穿黄色外套的人走在雨夜街道上。",
            "subject": "穿黄色外套的人",
            "scene": "雨后街道",
            "action": "向前行走",
            "camera": "中景跟拍",
            "lighting": "暖灯与冷夜对比",
            "style": "写实电影感",
            "keywords": ["雨夜", "街道"],
            "negativePrompt": "低清晰度",
            "prompt": "雨夜街道，一位穿黄色外套的人向前行走。",
            "englishPrompt": "A person in a yellow coat walks down a rainy street at night.",
        },
    )

    response = client.post(
        "/api/analyze-image",
        files={"file": ("reference.png", PNG_HEADER + b"minimal image payload", "image/png")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["analysis"]["descriptionSource"] == "vision"
    assert payload["analysis"]["visionStatus"] == "ok"
    assert payload["structured"]["camera"] == "中景跟拍"
    assert payload["englishPrompt"].startswith("A person")
    assert payload["prompt"].startswith("雨夜街道")
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_analyze_image_rejects_invalid_image_payload():
    response = client.post(
        "/api/analyze-image",
        files={"file": ("reference.png", b"not an image", "image/png")},
    )

    assert response.status_code == 400
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_analyze_returns_structured_result_without_external_video_tools(monkeypatch):
    metadata = {"duration": 4.0, "width": 1280, "height": 720, "frameRate": "24/1"}
    monkeypatch.setattr(main, "probe_video", lambda _path: metadata)
    monkeypatch.setattr(main, "probe_video_with_opencv", lambda _path: metadata)
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [])

    response = client.post(
        "/api/analyze",
        files={"file": ("sample.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "complete"
    assert payload["metadata"]["duration"] == 4.0
    assert payload["analysis"]["sceneDetection"] == "fallback"
    assert len(payload["shots"]) == 1
    assert payload["shots"][0]["evidence"]["keyframeTime"] == 2.0
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_build_shots_keeps_detected_scene_boundaries(monkeypatch):
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 1.25), (1.25, 3.5)])
    shots = main.build_shots(Path("unused.mp4"), {"duration": 3.5})
    assert [(shot["start"], shot["end"]) for shot in shots] == [(0.0, 1.25), (1.25, 3.5)]
    assert shots[1]["title"] == "动作展开"
    assert shots[0]["description"] != shots[1]["description"]



def test_build_video_structured_aggregates_shot_fields():
    summary = main.build_video_structured(
        [
            {
                "title": "wide street",
                "keywords": ["yellow coat", "rainy street"],
                "camera": "slow push-in",
                "lighting": "warm street lights",
                "description": "A person walks through a wet street.",
            },
            {
                "title": "shop window",
                "keywords": ["bakery", "rainy street"],
                "camera": "lateral move",
                "lighting": "warm interior light",
                "description": "The person pauses beside a shop window.",
            },
        ]
    )

    assert "yellow coat" in summary["subject"]
    assert "wide street" in summary["scene"]
    assert "shop window" in summary["action"]
    assert "slow push-in" in summary["camera"]
    assert "warm interior light" in summary["lighting"]
    assert summary["style"]
    assert summary["negativePrompt"]

def test_build_prompt_has_safe_empty_fallback():
    assert "视频分镜提示词" in main.build_prompt([])
    generic = main.build_prompt([{"description": "主体向前移动"}])
    assert "通用分镜模板" in generic
    assert "主体向前移动" in generic
    visual = main.build_prompt(
        [{"title": "橘猫跃上窗台", "description": "一只橘猫从木椅跃向采光的窗台。"}],
        description_source="vision",
    )
    assert "橘猫" in visual
    assert "通用分镜模板" not in visual
    assert "。；" not in visual
    assert "。。" not in visual


def test_analyze_applies_vision_descriptions(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 4.0, "width": 1280, "height": 720, "frameRate": "24/1"},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 2.0), (2.0, 4.0)])
    seen_spans = {}

    def fake_describe(_path, spans):
        seen_spans["value"] = spans
        return VisionResult(
            status="ok",
            model="vision-test",
            sampled_frames=4,
            descriptions={
                1: {
                    "title": "橘猫跃上窗台",
                    "description": "一只橘猫从木椅跃向采光的窗台。",
                    "keywords": ["橘猫", "窗台"],
                },
                2: {
                    "title": "窗边花朵轻轻摇动",
                    "description": "窗台上的白色小花在风里摆动，背景是暖色窗帘。",
                },
            },
        )

    monkeypatch.setattr(main, "describe_shots", fake_describe)
    response = client.post(
        "/api/analyze",
        files={"file": ("cats.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert seen_spans["value"] == [(0.0, 2.0), (2.0, 4.0)]
    assert payload["shots"][0]["title"] == "橘猫跃上窗台"
    assert payload["shots"][0]["keywords"] == ["橘猫", "窗台"]
    assert payload["shots"][1]["title"] == "窗边花朵轻轻摇动"
    assert payload["analysis"]["descriptionSource"] == "vision"
    assert payload["analysis"]["visionStatus"] == "ok"
    assert payload["analysis"]["visionModel"] == "vision-test"
    assert payload["analysis"]["coverage"] == {
        "sampledFrames": 4,
        "sampledShots": 2,
        "totalShots": 2,
    }
    assert "橘猫" in payload["structured"]["subject"]
    assert payload["structured"]["camera"]
    assert "橘猫" in payload["prompt"]
    assert "建立镜头" not in payload["prompt"]


def test_rejects_upload_above_configured_limit(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 4)
    response = client.post(
        "/api/analyze",
        files={"file": ("large.mp4", MP4_PAYLOAD, "video/mp4")},
    )
    assert response.status_code == 413
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_rejects_known_oversized_request_before_saving(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1024)

    async def fail_save(_file):
        raise AssertionError("oversized request should not reach save_upload")

    monkeypatch.setattr(main, "save_upload", fail_save)
    response = client.post(
        "/api/analyze",
        headers={"Origin": "http://localhost:5173"},
        files={
            "file": (
                "large.mp4",
                MP4_PAYLOAD + b"\x00" * (main.MULTIPART_OVERHEAD_BYTES + 2048),
                "video/mp4",
            )
        },
    )
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.json()["detail"] == "视频不能超过 1 MB"


def test_probe_video_falls_back_when_ffprobe_times_out(monkeypatch):
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(main.subprocess, "run", fake_run)
    assert main.probe_video(Path("slow.mp4")) == {
        "duration": 0,
        "width": None,
        "height": None,
        "frameRate": None,
    }


def test_probe_video_ignores_cover_art_and_handles_bad_duration(monkeypatch):
    payload = {
        "format": {"duration": "N/A"},
        "streams": [
            {
                "codec_type": "video",
                "width": 600,
                "height": 600,
                "r_frame_rate": "90000/1",
                "disposition": {"attached_pic": 1},
            },
            {"codec_type": "audio"},
            {
                "codec_type": "video",
                "width": 1280,
                "height": 720,
                "r_frame_rate": "24/1",
                "disposition": {"attached_pic": 0},
            },
        ],
    }
    completed = subprocess.CompletedProcess(
        args=["ffprobe"], returncode=0, stdout=json.dumps(payload), stderr=""
    )
    monkeypatch.setattr(main.subprocess, "run", lambda *args, **kwargs: completed)
    assert main.probe_video(Path("video.mp4")) == {
        "duration": 0,
        "width": 1280,
        "height": 720,
        "frameRate": "24/1",
    }


def test_probe_video_rejects_audio_only_ffprobe_payload(monkeypatch):
    payload = {"format": {"duration": "12.5"}, "streams": [{"codec_type": "audio"}]}
    completed = subprocess.CompletedProcess(
        args=["ffprobe"], returncode=0, stdout=json.dumps(payload), stderr=""
    )
    monkeypatch.setattr(main.subprocess, "run", lambda *args, **kwargs: completed)
    assert main.probe_video(Path("audio.mp4")) == {
        "duration": 0,
        "width": None,
        "height": None,
        "frameRate": None,
    }


def test_rejects_video_that_cannot_be_decoded(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 10.0, "width": None, "height": None, "frameRate": None},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [])
    monkeypatch.setattr(
        main,
        "probe_video_with_opencv",
        lambda _path: {"duration": 0, "width": None, "height": None, "frameRate": None},
    )

    response = client.post(
        "/api/analyze",
        files={"file": ("audio-only.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 422
    assert "无法解码视频" in response.json()["detail"]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_rejects_garbage_after_valid_video_header():
    response = client.post(
        "/api/analyze",
        files={"file": ("corrupt.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 422
    assert "无法解码视频" in response.json()["detail"]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_analyze_uses_scene_duration_when_ffprobe_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 0, "width": None, "height": None, "frameRate": None},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 1.25), (1.25, 3.5)])
    monkeypatch.setattr(
        main,
        "probe_video_with_opencv",
        lambda _path: {"duration": 0, "width": None, "height": None, "frameRate": None},
    )

    response = client.post(
        "/api/analyze",
        files={"file": ("sample.avi", AVI_PAYLOAD, "video/x-msvideo")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["metadata"]["duration"] == 3.5
    assert payload["analysis"]["sceneDetection"] == "pyscenedetect"
    assert [(shot["start"], shot["end"]) for shot in payload["shots"]] == [(0.0, 1.25), (1.25, 3.5)]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_analyze_uses_opencv_metadata_when_ffprobe_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 0, "width": None, "height": None, "frameRate": None},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [])
    monkeypatch.setattr(
        main,
        "probe_video_with_opencv",
        lambda _path: {"duration": 8.0, "width": 1280, "height": 720, "frameRate": "24/1"},
    )

    response = client.post(
        "/api/analyze",
        files={"file": ("sample.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["metadata"]["duration"] == 8.0
    assert payload["metadata"]["width"] == 1280
    assert payload["analysis"]["sceneDetection"] == "fallback"


def test_single_detected_scene_is_labelled_pyscenedetect(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 5.0, "width": 1280, "height": 720, "frameRate": "24/1"},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 5.0)])

    response = client.post(
        "/api/analyze",
        files={"file": ("single-shot.mp4", MP4_PAYLOAD, "video/mp4")},
    )

    assert response.status_code == 200
    assert response.json()["analysis"]["sceneDetection"] == "pyscenedetect"
    assert len(response.json()["shots"]) == 1


def test_removes_upload_when_analysis_raises(monkeypatch):
    def fail_analysis(_path):
        raise RuntimeError("analysis failed")

    monkeypatch.setattr(main, "probe_video", fail_analysis)
    with TestClient(main.app, raise_server_exceptions=False) as failing_client:
        response = failing_client.post(
            "/api/analyze",
            files={"file": ("sample.mp4", MP4_PAYLOAD, "video/mp4")},
        )

    assert response.status_code == 500
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_detect_scenes_finds_hard_cuts_in_synthetic_video(tmp_path):
    import cv2
    import numpy as np

    video_path = tmp_path / "hard-cuts.avi"
    random = np.random.default_rng(42)
    writer = cv2.VideoWriter(
        str(video_path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        24.0,
        (160, 90),
    )
    assert writer.isOpened()
    try:
        for _ in range(4):
            background = random.integers(0, 256, (90, 160, 3), dtype=np.uint8)
            for frame_index in range(30):
                frame = background.copy()
                color = tuple(int(value) for value in random.integers(0, 256, 3))
                cv2.circle(frame, (20 + frame_index * 4, 45), 10, color, -1)
                writer.write(frame)
    finally:
        writer.release()

    scenes = main.detect_scenes(video_path)
    metadata = main.probe_video_with_opencv(video_path)

    assert len(scenes) == 4
    assert [(round(start, 2), round(end, 2)) for start, end in scenes] == [
        (0.0, 1.25),
        (1.25, 2.5),
        (2.5, 3.75),
        (3.75, 5.0),
    ]
    assert metadata == {"duration": 5.0, "width": 160, "height": 90, "frameRate": "24/1"}
