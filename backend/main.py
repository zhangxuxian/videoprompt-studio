from __future__ import annotations

import json
import math
import os
import subprocess
import uuid
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from vision import describe_image, describe_shots, get_vision_config

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")
UPLOAD_DIR = ROOT / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("VIDEO_PROMPT_MAX_UPLOAD_BYTES", str(200 * 1024 * 1024)))
MULTIPART_OVERHEAD_BYTES = 64 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".avi"}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
FFPROBE_TIMEOUT_SECONDS = 15
VERSION = "0.6.0"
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


def upload_limit_message() -> str:
    return f"视频不能超过 {max(1, MAX_UPLOAD_BYTES // (1024 * 1024))} MB"


@app.middleware("http")
async def reject_oversized_uploads(request, call_next):
    """Reject known oversized multipart requests before FastAPI spools them."""
    if request.method == "POST" and request.url.path == "/api/analyze":
        content_length = request.headers.get("content-length")
        try:
            declared_length = int(content_length or "")
        except ValueError:
            declared_length = 0
        if declared_length > MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES:
            return JSONResponse(status_code=413, content={"detail": upload_limit_message()})
    return await call_next(request)


# CORS must wrap the early upload-limit response so browser clients can read
# the 413 detail instead of treating it as a network error.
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


@app.get("/api/config")
def public_config() -> dict[str, int | bool]:
    """Expose non-secret frontend settings."""
    return {"maxUploadBytes": MAX_UPLOAD_BYTES, "visionEnabled": get_vision_config() is not None}


def has_supported_video_signature(header: bytes) -> bool:
    """Reject obvious non-video uploads before writing them to disk."""
    if len(header) < 12:
        return False
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return True
    if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return True
    return header[4:8] in {
        b"ftyp",
        b"styp",
        b"moov",
        b"mdat",
        b"wide",
        b"free",
        b"skip",
        b"uuid",
        b"moof",
        b"meta",
    }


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
                "format=duration:stream=codec_type,width,height,r_frame_rate:stream_disposition=attached_pic",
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
        try:
            duration = round(float((payload.get("format") or {}).get("duration", 0)), 3)
        except (TypeError, ValueError):
            duration = 0
        streams = payload.get("streams") or []
        video_streams = [
            item
            for item in streams
            if item.get("codec_type") == "video" and not (item.get("disposition") or {}).get("attached_pic")
        ]
        stream = next((item for item in video_streams if "width" in item), None)
        if stream is None:
            return empty
        return {
            "duration": duration,
            "width": stream.get("width"),
            "height": stream.get("height"),
            "frameRate": stream.get("r_frame_rate"),
        }
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        return empty


def probe_video_with_opencv(path: Path) -> dict[str, Any]:
    """Decode the first frame and read approximate metadata without ffprobe."""
    empty = {"duration": 0, "width": None, "height": None, "frameRate": None}
    capture = None
    try:
        import cv2

        capture = cv2.VideoCapture(str(path))
        if not capture.isOpened():
            return empty
        ok, frame = capture.read()
        if not ok or frame is None:
            return empty

        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
        frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = frame_count / fps if fps > 0 and frame_count > 0 else 0
        frame_rate = None
        if math.isfinite(fps) and fps > 0:
            rate = Fraction(fps).limit_denominator(1001)
            frame_rate = f"{rate.numerator}/{rate.denominator}"
        height, width = frame.shape[:2]
        return {
            "duration": round(duration, 3) if math.isfinite(duration) else 0,
            "width": width,
            "height": height,
            "frameRate": frame_rate,
        }
    except Exception:  # noqa: BLE001 - optional fallback must not break analysis
        return empty
    finally:
        if capture is not None:
            capture.release()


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


def build_prompt(shots: list[dict[str, Any]], description_source: str = "template") -> str:
    """Build a reusable prompt from content-aware or template shot descriptions."""
    descriptions = [shot["description"] for shot in shots if shot.get("description")]
    if not descriptions:
        return "视频分镜提示词：保持主体连续，使用稳定的镜头运动，输出清晰而连贯的画面。"
    if description_source == "template":
        lead = "通用分镜模板（未配置视觉模型）："
    elif description_source == "mixed":
        lead = "视频分镜提示词（部分镜头为规则模板）："
    else:
        lead = "视频分镜提示词："
    if description_source in {"vision", "mixed"}:
        parts = [
            f"镜头 {index}「{shot.get('title') or '未命名镜头'}」：{shot['description']}"
            for index, shot in enumerate(shots, start=1)
            if shot.get("description")
        ]
    else:
        parts = descriptions
    parts = [part.strip().rstrip("。.!！?？;；，, ") for part in parts]
    return lead + "；".join(parts) + "。保持主体造型、场景、光线与画面风格在各镜头间一致，镜头顺序与节奏自然连贯。"



def build_video_structured(shots: list[dict[str, Any]]) -> dict[str, str]:
    """Aggregate shot-level vision output into the overview fields used by the UI."""

    def unique_values(key: str, limit: int = 6) -> list[str]:
        values: list[str] = []
        for shot in shots:
            value = shot.get(key)
            candidates = value if isinstance(value, list) else [value]
            for candidate in candidates:
                if not isinstance(candidate, str):
                    continue
                cleaned = " ".join(candidate.split()).strip()
                if not cleaned or cleaned in values or cleaned in {"无法确定", "待补充"}:
                    continue
                values.append(cleaned)
                if len(values) >= limit:
                    return values
        return values

    keywords = unique_values("keywords", limit=5)
    titles = unique_values("title", limit=5)
    cameras = unique_values("camera", limit=5)
    lighting = unique_values("lighting", limit=5)
    descriptions = unique_values("description", limit=2)

    return {
        "subject": "、".join(keywords) if keywords else (descriptions[0] if descriptions else "视频主体与外观待补充"),
        "scene": "、".join(titles) if titles else "视频中的场景与环境待补充",
        "action": "；".join(titles) if titles else "视频动作与变化待补充",
        "camera": "；".join(cameras) if cameras else "镜头语言待补充",
        "lighting": "；".join(lighting) if lighting else "光线与色彩待补充",
        "style": "连续分镜，保持主体、场景、光线和色彩在镜头间一致",
        "negativePrompt": "主体身份变化、镜头顺序混乱、光线跳变、画面抖动、低清晰度、过曝、畸形、杂乱背景",
    }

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
    """Validate and stream an upload to disk within the configured size limit."""
    suffix = Path(file.filename or "").suffix.lower()
    first_chunk = await file.read(1024 * 1024)
    if not has_supported_video_signature(first_chunk):
        raise HTTPException(status_code=400, detail="文件内容不是有效的 MP4、MOV、WEBM、M4V 或 AVI 视频")

    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with destination.open("wb") as output:
            chunk = first_chunk
            while chunk:
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=upload_limit_message())
                output.write(chunk)
                chunk = await file.read(1024 * 1024)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination, size


def has_supported_image_signature(header: bytes, suffix: str) -> bool:
    """Reject obvious non-image uploads before writing them to disk."""
    if suffix in {".jpg", ".jpeg"}:
        return header[:3] == b"\xff\xd8\xff"
    if suffix == ".png":
        return header[:8] == b"\x89PNG\r\n\x1a\n"
    if suffix == ".webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


async def save_image_upload(file: UploadFile) -> tuple[Path, int]:
    """Stream a validated image to the temporary upload directory."""
    suffix = Path(file.filename or "").suffix.lower()
    first_chunk = await file.read(1024 * 1024)
    if not has_supported_image_signature(first_chunk, suffix):
        raise HTTPException(status_code=400, detail="文件内容不是有效的 JPG、PNG 或 WEBP 图片")

    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with destination.open("wb") as output:
            chunk = first_chunk
            while chunk:
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=upload_limit_message())
                output.write(chunk)
                chunk = await file.read(1024 * 1024)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination, size


def probe_image(path: Path) -> dict[str, Any]:
    """Read image dimensions without making the image part of the API response."""
    try:
        import cv2

        image = cv2.imread(str(path))
        if image is None:
            return {"width": None, "height": None}
        height, width = image.shape[:2]
        return {"width": width, "height": height}
    except Exception:  # noqa: BLE001 - optional metadata must not block fallback mode
        return {"width": None, "height": None}


def build_image_fallback_prompt(structured: dict[str, str]) -> str:
    return (
        "电影感写实画面，"
        f"{structured['subject']}，{structured['scene']}，{structured['action']}，"
        f"{structured['camera']}，{structured['lighting']}，{structured['style']}。"
        f"避免{structured['negativePrompt']}。"
    )


@app.post("/api/analyze-image")
async def analyze_image(file: Annotated[UploadFile, File(...)]) -> dict[str, Any]:
    """Analyze one still image and return structured generation guidance."""
    suffix = Path(file.filename or "").suffix.lower()
    if not file.filename or suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 JPG、PNG 或 WEBP 图片")

    destination, size = await save_image_upload(file)
    try:
        metadata = await run_in_threadpool(probe_image, destination)
        vision = await run_in_threadpool(describe_image, destination)
        if vision.get("description"):
            structured = {
                "subject": vision.get("subject") or vision["description"],
                "scene": vision.get("scene") or "画面中的可见环境与空间层次",
                "action": vision.get("action") or "保持主体的自然状态",
                "camera": vision.get("camera") or "静态构图",
                "lighting": vision.get("lighting") or "根据参考画面保持光线方向",
                "style": vision.get("style") or "保持参考画面的视觉风格",
                "negativePrompt": vision.get("negativePrompt") or "低清晰度、过曝、畸形、杂乱背景",
            }
            description = vision["description"]
            description_source = "vision"
        else:
            structured = {
                "subject": "画面主体与外观",
                "scene": "保持参考画面的环境和空间层次",
                "action": "保持主体的自然状态",
                "camera": "静态中景，构图稳定",
                "lighting": "保持参考画面的光线方向与色调",
                "style": "电影感写实，细节清晰",
                "negativePrompt": "低清晰度、过曝、畸形、杂乱背景",
            }
            description = "参考画面中的主体、环境、构图和光线关系。"
            description_source = "template"

        shot = {
            "index": 1,
            "start": 0,
            "end": 0,
            "time": "单帧画面",
            "title": vision.get("title") or "参考画面构图",
            "description": description,
            "keywords": vision.get("keywords") or ["主体", "构图", "光线"],
            "camera": structured["camera"],
            "lighting": structured["lighting"],
            "evidence": {"keyframeTime": 0},
        }
        prompt = vision.get("prompt") or build_image_fallback_prompt(structured)
        english_prompt = vision.get("englishPrompt") or "Cinematic realistic frame, preserve the subject, environment, composition, lighting direction and visual style of the reference image."
        return {
            "status": "complete",
            "filename": file.filename,
            "mediaType": "image",
            "metadata": {**metadata, "size": size, "duration": 0},
            "shots": [shot],
            "structured": structured,
            "prompt": prompt,
            "englishPrompt": english_prompt,
            "analysis": {"sceneDetection": "image", "descriptionSource": description_source, "visionStatus": vision.get("status", "disabled"), **({"visionModel": vision["model"]} if vision.get("model") else {})},
        }
    finally:
        destination.unlink(missing_ok=True)


@app.post("/api/analyze")
async def analyze_video(file: Annotated[UploadFile, File(...)]) -> dict[str, Any]:
    """Analyze one supported video and return metadata, shots, and a prompt."""
    suffix = Path(file.filename or "").suffix.lower()
    if not file.filename or suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 MP4、MOV、WEBM、M4V 和 AVI 视频")

    destination, size = await save_upload(file)
    try:
        metadata = await run_in_threadpool(probe_video, destination)
        scenes = await run_in_threadpool(detect_scenes, destination)
        if not scenes or metadata.get("width") is None:
            fallback = await run_in_threadpool(probe_video_with_opencv, destination)
            if not scenes and not fallback.get("width"):
                raise HTTPException(status_code=422, detail="无法解码视频，请确认文件完整且格式受支持")
            for key, value in fallback.items():
                if not metadata.get(key):
                    metadata[key] = value
        if scenes and not metadata.get("duration"):
            # ffprobe is optional. Keep a usable duration when SceneDetect can
            # still determine it from the decoded video.
            metadata["duration"] = round(max(end for _, end in scenes), 3)
        shots = build_shots(destination, metadata, scenes=scenes)
        shot_spans = [(shot["start"], shot["end"]) for shot in shots]
        vision = await run_in_threadpool(describe_shots, destination, shot_spans)
        for shot in shots:
            description = vision.descriptions.get(shot["index"])
            if description:
                shot.update(description)
        if not vision.descriptions:
            description_source = "template"
        elif len(vision.descriptions) == len(shots):
            description_source = "vision"
        else:
            description_source = "mixed"
        analysis: dict[str, Any] = {
            "sceneDetection": "pyscenedetect" if scenes else "fallback",
            "descriptionSource": description_source,
            "visionStatus": vision.status,
            "coverage": {
                "sampledFrames": vision.sampled_frames,
                "sampledShots": len(vision.descriptions),
                "totalShots": len(shots),
            },
        }
        if vision.model:
            analysis["visionModel"] = vision.model
        return {
            "status": "complete",
            "filename": file.filename,
            "mediaType": "video",
            "metadata": {**metadata, "size": size},
            "shots": shots,
            "prompt": build_prompt(shots, description_source),
            "structured": build_video_structured(shots),
            "analysis": analysis,
        }
    finally:
        # The MVP is stateless. Remove the temporary upload after analysis so a
        # public demo cannot slowly fill its disk.
        destination.unlink(missing_ok=True)
