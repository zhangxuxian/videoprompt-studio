import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main

client = TestClient(main.app)


def test_health_includes_release_version():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "videoprompt-api",
        "version": "0.3.0",
    }


def test_rejects_unsupported_extension():
    response = client.post(
        "/api/analyze",
        files={"file": ("notes.txt", b"not a video", "text/plain")},
    )
    assert response.status_code == 400
    assert "仅支持" in response.json()["detail"]


def test_analyze_returns_structured_result_without_external_video_tools(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 4.0, "width": 1280, "height": 720, "frameRate": "24/1"},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [])

    response = client.post(
        "/api/analyze",
        files={"file": ("sample.mp4", b"minimal test payload", "video/mp4")},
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


def test_build_prompt_has_safe_empty_fallback():
    assert "电影感短片" in main.build_prompt([])
    assert "电影感分镜" in main.build_prompt([{"description": "主体向前移动"}])


def test_rejects_upload_above_configured_limit(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 4)
    response = client.post(
        "/api/analyze",
        files={"file": ("large.mp4", b"12345", "video/mp4")},
    )
    assert response.status_code == 413
    assert not list(main.UPLOAD_DIR.glob("*"))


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


def test_analyze_uses_scene_duration_when_ffprobe_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 0, "width": None, "height": None, "frameRate": None},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 1.25), (1.25, 3.5)])

    response = client.post(
        "/api/analyze",
        files={"file": ("sample.avi", b"minimal test payload", "video/x-msvideo")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["metadata"]["duration"] == 3.5
    assert payload["analysis"]["sceneDetection"] == "pyscenedetect"
    assert [(shot["start"], shot["end"]) for shot in payload["shots"]] == [(0.0, 1.25), (1.25, 3.5)]
    assert not list(main.UPLOAD_DIR.glob("*"))


def test_single_detected_scene_is_labelled_pyscenedetect(monkeypatch):
    monkeypatch.setattr(
        main,
        "probe_video",
        lambda _path: {"duration": 5.0, "width": 1280, "height": 720, "frameRate": "24/1"},
    )
    monkeypatch.setattr(main, "detect_scenes", lambda _path: [(0.0, 5.0)])

    response = client.post(
        "/api/analyze",
        files={"file": ("single-shot.mp4", b"minimal test payload", "video/mp4")},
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
            files={"file": ("sample.mp4", b"minimal test payload", "video/mp4")},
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

    assert len(scenes) == 4
    assert [(round(start, 2), round(end, 2)) for start, end in scenes] == [
        (0.0, 1.25),
        (1.25, 2.5),
        (2.5, 3.75),
        (3.75, 5.0),
    ]
