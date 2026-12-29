from __future__ import annotations

import json
import os
import subprocess
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("VIDEO_PROMPT_MAX_UPLOAD_BYTES", str(200 * 1024 * 1024)))
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".avi"}
FFPROBE_TIMEOUT_SECONDS = 15
VERSION = "0.3.0"
SHOT_TEMPLATES = (
    ("建立镜头", "用环境或主体建立空间关系，确定构图、光线和画面基调"),
    ("动作展开", "跟随主体动作并保持方向连贯，交代动作与环境的关系"),
    ("细节停留", "靠近关键细节或情绪瞬间，突出材质、光线和神态"),
    ("收束镜头", "让动作自然停下或缓慢拉远，保留完整空间关系和余韵"),
)

app = FastAPI(
    title="VideoPrompt Studio API",
    description="Turn a reference video into structured shots and a reusable prompt.",
    version=VERSION,
)
allowed_origins = os.getenv("VIDEO_PROMPT_ALLOWED_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins.split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Return a small readiness response for Docker and local development."""
    return {"status": "ok", "service": "videoprompt-api", "version": VERSION}


def probe_video(path: Path) -> dict[str, Any]:
    """Read basic media metadata when ffprobe is installed.

    ffprobe is optional. A zeroed metadata object lets the rest of the pipeline
    keep working in environments where only scene fallback analysis is available.
    """
    empty = {"duration": 0, "width": None, "height": None, "frameRate": None}
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=width,height,r_frame_rate",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=FFPROBE_TIMEOUT_SECONDS,
        )
        payload = json.loads(result.stdout)
        stream = next((item for item in payload.get("streams", []) if "width" in item), {})
        return {
            "duration": round(float(payload.get("format", {}).get("duration", 0)), 3),
            "width": stream.get("width"),
            "height": stream.get("height"),
            "frameRate": stream.get("r_frame_rate"),
        }
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return empty


def detect_scenes(path: Path) -> list[tuple[float, float]]:
    """Return scene boundaries using PySceneDetect when available."""
    try:
        from scenedetect import ContentDetector, SceneManager, open_video

        video = open_video(str(path))
        manager = SceneManager()
        manager.add_detector(ContentDetector(threshold=27.0, min_scene_len=12))
        manager.detect_scenes(video=video)
        return [(start.seconds, end.seconds) for start, end in manager.get_scene_list()]
    except Exception:  # noqa: BLE001 - scene detection is best-effort
        # Scene detection is an enhancement. The deterministic single-shot
        # fallback keeps the API useful when OpenCV or a codec is unavailable.
        return []


def build_prompt(shots: list[dict[str, Any]]) -> str:
    """Build a reusable Chinese prompt from the structured shot descriptions."""
    descriptions = [shot["description"] for shot in shots if shot.get("description")]
    if not descriptions:
        return "电影感短片，保持主体连续，使用自然光和稳定的镜头运动，输出清晰而真实的画面。"
    return (
        "电影感分镜："
        + "；".join(descriptions)
        + "。整体保持自然写实的质感、稳定的运动和连贯的镜头衔接。"
    )


def build_shots(
    path: Path,
    metadata: dict[str, Any],
    scenes: list[tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """Convert detected scene boundaries into the public shot schema."""
    if scenes is None:
        scenes = detect_scenes(path)
    duration = float(metadata.get("duration") or 0)
    if not scenes:
        duration = duration or 15.0
        scenes = [(0.0, duration)]

    shots: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(scenes):
        if index < len(SHOT_TEMPLATES):
            title, description = SHOT_TEMPLATES[index]
        else:
            title, description = f"镜头 {index + 1}", "延续主体与场景关系，保持镜头节奏和视觉连续性"
        shots.append(
            {
                "index": index + 1,
                "start": round(start, 3),
                "end": round(end, 3),
                "time": f"{start:05.2f} — {end:05.2f}",
                "title": title,
                "description": description,
                "evidence": {"keyframeTime": round((start + end) / 2, 3)},
            }
        )
    return shots


async def save_upload(file: UploadFile) -> tuple[Path, int]:
    """Stream an upload to disk while enforcing the configured size limit."""
    suffix = Path(file.filename or "").suffix.lower()
    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with destination.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=f"视频不能超过 {max(1, MAX_UPLOAD_BYTES // (1024 * 1024))} MB")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return destination, size


@app.post("/api/analyze")
async def analyze_video(file: Annotated[UploadFile, File(...)]) -> dict[str, Any]:
    """Analyze one supported video and return metadata, shots, and a prompt."""
    suffix = Path(file.filename or "").suffix.lower()
    if not file.filename or suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 MP4、MOV、WEBM、M4V 和 AVI 视频")

    destination, size = await save_upload(file)
    try:
        metadata = probe_video(destination)
        scenes = detect_scenes(destination)
        if scenes and not metadata.get("duration"):
            # ffprobe is optional. Keep a usable duration when SceneDetect can
            # still determine it from the decoded video.
            metadata["duration"] = round(max(end for _, end in scenes), 3)
        shots = build_shots(destination, metadata, scenes=scenes)
        return {
            "status": "complete",
            "filename": file.filename,
            "metadata": {**metadata, "size": size},
            "shots": shots,
            "prompt": build_prompt(shots),
            "analysis": {"sceneDetection": "pyscenedetect" if scenes else "fallback"},
        }
    finally:
        # The MVP is stateless. Remove the temporary upload after analysis so a
        # public demo cannot slowly fill its disk.
        destination.unlink(missing_ok=True)
