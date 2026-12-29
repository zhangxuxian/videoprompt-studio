import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import vision

SAMPLE_VIDEO = ROOT / "docs" / "sample-walk.mp4"


def test_vision_config_is_optional(monkeypatch):
    monkeypatch.delenv("VIDEO_PROMPT_VISION_API_KEY", raising=False)
    assert vision.get_vision_config() is None


def test_vision_config_reads_custom_provider(monkeypatch):
    monkeypatch.setenv("VIDEO_PROMPT_VISION_API_KEY", "test-key")
    monkeypatch.setenv("VIDEO_PROMPT_VISION_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("VIDEO_PROMPT_VISION_MODEL", "vision-test")
    monkeypatch.setenv("VIDEO_PROMPT_VISION_REASONING", "low")
    config = vision.get_vision_config()
    assert config is not None
    assert config.base_url == "https://example.test/v1"
    assert config.model == "vision-test"
    assert config.reasoning_effort == "low"
    assert "test-key" not in repr(config)


def test_parse_descriptions_handles_code_fences_and_filters_bad_items():
    text = """```json
    {"shots": [
      {"index": "1", "title": "  橘猫跃上窗台  ", "description": "一只 橘猫从木椅跃向窗台。",
       "keywords": ["橘猫", "窗台", 7], "camera": "固定", "lighting": "暖色晨光"},
      {"index": 99, "title": "应被忽略", "description": "编号不在请求中。"},
      {"index": 2, "title": "", "description": "缺少标题。"}
    ]}
    ```"""
    result = vision._parse_descriptions(text, {1, 2})
    assert result == {
        1: {
            "title": "橘猫跃上窗台",
            "description": "一只 橘猫从木椅跃向窗台。",
            "keywords": ["橘猫", "窗台"],
            "camera": "固定",
            "lighting": "暖色晨光",
        }
    }


def test_describe_shots_sends_keyframes_and_parses_response(monkeypatch):
    monkeypatch.setenv("VIDEO_PROMPT_VISION_API_KEY", "test-key")
    monkeypatch.setenv("VIDEO_PROMPT_VISION_MODEL", "vision-test")
    seen = {}

    def fake_call(config, content):
        seen["model"] = config.model
        seen["images"] = [item for item in content if item["type"] == "input_image"]
        seen["labels"] = [item["text"] for item in content if item["type"] == "input_text"]
        return json.dumps(
            {
                "shots": [
                    {
                        "index": 1,
                        "title": "雨夜行人走过灯下",
                        "description": "一名穿黄色雨衣的行人走过湿漉漉的街道。",
                        "keywords": ["雨夜", "行人", "黄色雨衣"],
                    },
                    {
                        "index": 2,
                        "title": "热气升起的纸杯",
                        "description": "一只手持着冒热气的纸杯，背景是雨窗与暖色灯光。",
                        "camera": "固定",
                    },
                ]
            }
        )

    monkeypatch.setattr(vision, "_call_vision_api", fake_call)
    result = vision.describe_shots(SAMPLE_VIDEO, [(0.0, 2.0), (4.0, 6.0)])

    assert result.status == "ok"
    assert result.model == "vision-test"
    assert result.sampled_frames == 4
    assert seen["model"] == "vision-test"
    assert len(seen["images"]) == 4
    assert seen["images"][0]["image_url"].startswith("data:image/jpeg;base64,")
    assert "镜头 1" in seen["labels"][0]
    assert result.descriptions[1]["title"] == "雨夜行人走过灯下"
    assert result.descriptions[2]["camera"] == "固定"


def test_frame_allocation_covers_all_shots_and_scales_with_duration():
    counts = vision._allocate_frame_counts(
        [(0.0, 1.0), (1.0, 4.0), (4.0, 10.0), (10.0, 22.0)],
        96,
    )
    assert len(counts) == 4
    assert all(count >= 1 for count in counts)
    assert counts[3] > counts[1]
    assert sum(counts) <= 96

    limited = vision._allocate_frame_counts([(0.0, 1.0)] * 6, 3)
    assert limited == [1, 1, 1, 1, 1, 1]


def test_sample_times_span_each_shot():
    times = vision._sample_times(10.0, 20.0, 4)
    assert len(times) == 4
    assert times == sorted(times)
    assert 10.0 < times[0] < times[-1] < 20.0
    assert times[0] < 11.0
    assert times[-1] > 19.0


def test_describe_shots_marks_partial_result(monkeypatch):
    monkeypatch.setenv("VIDEO_PROMPT_VISION_API_KEY", "test-key")
    monkeypatch.setenv("VIDEO_PROMPT_VISION_MODEL", "vision-test")
    monkeypatch.setattr(
        vision,
        "_call_vision_api",
        lambda _config, _content: json.dumps(
            {"shots": [{"index": 1, "title": "窗前的人影", "description": "一个人站在窗前。"}]}
        ),
    )

    result = vision.describe_shots(SAMPLE_VIDEO, [(0.0, 2.0), (4.0, 6.0)])

    assert result.status == "partial"
    assert list(result.descriptions) == [1]


def test_describe_shots_hides_provider_errors(monkeypatch):
    monkeypatch.setenv("VIDEO_PROMPT_VISION_API_KEY", "test-key")
    monkeypatch.setattr(vision.time, "sleep", lambda _seconds: None)

    def fail(_config, _content):
        raise RuntimeError("vision API returned HTTP 503")

    monkeypatch.setattr(vision, "_call_vision_api", fail)
    result = vision.describe_shots(SAMPLE_VIDEO, [(0.0, 2.0)])
    assert result.status == "error"
    assert result.descriptions == {}


def test_describe_shots_retries_a_transient_failure(monkeypatch):
    monkeypatch.setenv("VIDEO_PROMPT_VISION_API_KEY", "test-key")
    monkeypatch.setattr(vision.time, "sleep", lambda _seconds: None)
    attempts = {"count": 0}

    def flaky(_config, _content):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("temporary transport error")
        return json.dumps(
            {"shots": [{"index": 1, "title": "窗边花朵", "description": "窗台上的小花在风中摇动。"}]}
        )

    monkeypatch.setattr(vision, "_call_vision_api", flaky)
    result = vision.describe_shots(SAMPLE_VIDEO, [(0.0, 2.0)])
    assert attempts["count"] == 2
    assert result.status == "ok"
    assert result.descriptions[1]["title"] == "窗边花朵"
