import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import run as api_runner


def test_native_runner_uses_import_string_for_reload(monkeypatch):
    captured = {}

    def fake_run(target, **kwargs):
        captured.update(target=target, **kwargs)

    monkeypatch.setattr(api_runner.uvicorn, "run", fake_run)
    monkeypatch.setenv("VIDEO_PROMPT_API_RELOAD", "1")

    api_runner.main()

    assert captured["target"] == "main:app"
    assert captured["reload"] is True
    assert captured["app_dir"] == str(api_runner.ROOT)


def test_native_runner_uses_app_object_without_reload(monkeypatch):
    captured = {}

    def fake_run(target, **kwargs):
        captured.update(target=target, **kwargs)

    monkeypatch.setattr(api_runner.uvicorn, "run", fake_run)
    monkeypatch.delenv("VIDEO_PROMPT_API_RELOAD", raising=False)

    api_runner.main()

    assert captured["target"] is main.app
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8000
    assert captured["reload"] is False
    assert captured["app_dir"] == str(api_runner.ROOT)
