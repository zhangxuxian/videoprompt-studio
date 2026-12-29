from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="VideoPrompt Studio API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "videoprompt-api"}

@app.post("/api/analyze")
async def analyze_video(file: UploadFile = File(...)) -> dict[str, Any]:
    """MVP endpoint placeholder.

    Production flow will store the upload, run FFmpeg/PySceneDetect in a worker,
    send keyframes to a vision model, and persist the storyboard in PostgreSQL.
    """
    return {
        "status": "queued",
        "filename": file.filename,
        "message": "Analysis worker not connected yet. The static frontend currently uses demo analysis.",
    }
