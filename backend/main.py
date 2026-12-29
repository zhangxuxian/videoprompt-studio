from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = 200 * 1024 * 1024

app = FastAPI(title="VideoPrompt Studio API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "videoprompt-api", "version": "0.2.0"}


def probe_video(path: Path) -> dict[str, Any]:
    """Read basic media metadata when ffprobe is installed."""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries",
                "format=duration:stream=width,height,r_frame_rate",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, check=True,
        )
        payload = json.loads(result.stdout)
        stream = next((s for s in payload.get("streams", []) if "width" in s), {})
        return {
            "duration": round(float(payload.get("format", {}).get("duration", 0)), 3),
            "width": stream.get("width"),
            "height": stream.get("height"),
            "frameRate": stream.get("r_frame_rate"),
        }
    except (FileNotFoundError, subprocess.CalledProcessError, ValueError, json.JSONDecodeError):
        return {"duration": 0, "width": None, "height": None, "frameRate": None}


def detect_scenes(path: Path) -> list[tuple[float, float]]:
    """Return scene boundaries using PySceneDetect when available."""
    try:
        from scenedetect import ContentDetector, SceneManager, open_video

        video = open_video(str(path))
        manager = SceneManager()
        manager.add_detector(ContentDetector(threshold=27.0, min_scene_len=12))
        manager.detect_scenes(video=video)
        return [(start.get_seconds(), end.get_seconds()) for start, end in manager.get_scene_list()]
    except Exception:
        return []


def build_prompt(shots: list[dict[str, Any]]) -> str:
    descriptions = [shot["description"] for shot in shots]
    if not descriptions:
        return "电影感短片，保持主体一致，使用自然光线和稳定运镜，输出清晰的镜头节奏。"
    return "电影感短片，" + "。随后".join(descriptions) + "。整体采用自然写实风格，细腻光影，稳定运动，画面节奏舒缓。"


def build_shots(path: Path, metadata: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = detect_scenes(path)
    duration = float(metadata.get("duration") or 0)
    if not scenes:
        duration = duration or 15.0
        scenes = [(0.0, duration)]
    labels = ["环境建立", "动作发展", "情绪停留", "收束镜头"]
    shots: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(scenes):
        shots.append({
            "index": index + 1,
            "start": round(start, 3),
            "end": round(end, 3),
            "time": f"{start:05.2f} — {end:05.2f}",
            "title": labels[index] if index < len(labels) else f"镜头 {index + 1}",
            "description": "主体保持清晰，镜头记录场景变化和动作关系",
            "evidence": {"keyframeTime": round((start + end) / 2, 3)},
        })
    return shots


@app.post("/api/analyze")
async def analyze_video(file: UploadFile = File(...)) -> dict[str, Any]:
    allowed = {".mp4", ".mov", ".webm", ".m4v", ".avi"}
    if not file.filename or Path(file.filename).suffix.lower() not in allowed:
        raise HTTPException(status_code=400, detail="仅支持 MP4、MOV、WEBM、M4V 或 AVI 视频")

    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}{Path(file.filename).suffix.lower()}"
    size = 0
    with destination.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="视频不能超过 200 MB")
            output.write(chunk)

    metadata = probe_video(destination)
    shots = build_shots(destination, metadata)
    return {
        "status": "complete",
        "filename": file.filename,
        "metadata": {**metadata, "size": size},
        "shots": shots,
        "prompt": build_prompt(shots),
        "analysis": {"sceneDetection": "pyscenedetect" if len(shots) > 1 else "fallback"},
    }
