"""Native entry point for the VideoPrompt Studio API."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if sys.platform == "win32":
    selector_policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if selector_policy is not None:
        asyncio.set_event_loop_policy(selector_policy())

import uvicorn

from main import app


def main() -> None:
    host = os.getenv("VIDEO_PROMPT_API_HOST", "127.0.0.1")
    port = int(os.getenv("VIDEO_PROMPT_API_PORT", "8000"))
    reload = os.getenv("VIDEO_PROMPT_API_RELOAD", "0").lower() in {"1", "true", "yes"}
    # Uvicorn requires an import string (not an app object) when reload is enabled.
    target = "main:app" if reload else app
    uvicorn.run(target, host=host, port=port, reload=reload, app_dir=str(ROOT))


if __name__ == "__main__":
    main()
