# VideoPrompt Studio

Open-source MVP for reverse-engineering reference videos into structured shot breakdowns and reusable AI video prompts.

![VideoPrompt Studio demo](docs/demo.svg)

## What it does

VideoPrompt Studio accepts a short reference video, detects shot boundaries, extracts basic media metadata, and returns an editable storyboard JSON plus a reusable prompt. The frontend keeps working in demo mode when the local API is unavailable.

### Highlights

- MP4, MOV, WebM, M4V, and AVI uploads
- ffprobe metadata extraction for duration, dimensions, frame rate, and size
- PySceneDetect shot boundary detection with a safe fallback
- Structured shot JSON with time ranges, descriptions, and keyframe timestamps
- Copyable prompt and downloadable storyboard JSON
- Upload validation, HTML escaping, temporary-file cleanup, and configurable CORS
- Docker Compose setup with a static frontend, Nginx, and FastAPI

## Architecture

flowchart LR
  UI[Static frontend] -->|POST /api/analyze| API[FastAPI]
  API --> META[ffprobe metadata]
  API --> SCENE[PySceneDetect]
  META --> JSON[Storyboard JSON]
  SCENE --> JSON
  JSON --> UI

The current release is intentionally self-contained. Vision-language analysis, OCR, speech recognition, persistence, and asynchronous jobs are planned extensions.

## Quick start

### Docker Compose

Requires Docker Desktop.

    docker compose up --build

Open http://localhost:5173. The API health endpoint is available at http://localhost:8000/health.

Stop the stack with:

    docker compose down

On Windows PowerShell, you can also run ./start.ps1. On macOS or Linux, run ./start.sh.

### Local development

Requires Python 3.11+ and FFmpeg with ffprobe on PATH.

Start the API:

    cd backend
    python -m venv .venv
    # Windows: .\.venv\Scripts\Activate.ps1
    # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn main:app --reload --port 8000

In a second terminal, serve the frontend:

    python -m http.server 5173

Open http://localhost:5173. Set window.VIDEOPROMPT_API before loading the frontend when the API is hosted elsewhere.

## API example

    curl -X POST http://localhost:8000/api/analyze -F "file=@./sample.mp4"

The response contains status, filename, metadata, shots, and prompt fields. Each shot includes an index, time range, title, description, and evidence keyframe timestamp.

## Tests

Install the backend requirements, then run:

    pytest -q

The suite covers health checks, file validation, upload-size limits, fallback analysis, scene boundaries, and structured response generation.

## Repository layout

    video-prompt-studio/
    ├── index.html
    ├── styles.css
    ├── app.js
    ├── backend/main.py
    ├── backend/requirements.txt
    ├── backend/Dockerfile
    ├── backend/tests/test_main.py
    ├── docs/demo.svg
    ├── docker-compose.yml
    ├── Dockerfile.frontend
    ├── nginx.conf
    ├── start.ps1
    ├── start.sh
    ├── .github/workflows/ci.yml
    └── README.md

## Limitations and roadmap

- The MVP uses deterministic placeholder descriptions for shot content. A vision-language model can be connected later.
- Uploaded files are analyzed during the request and removed afterward. There is no account, database, or job history yet.
- Production deployments should narrow CORS and add authentication, rate limiting, and object storage.
- Planned work includes keyframe previews, OCR, Whisper transcription, asynchronous jobs, and persisted projects.

## Resume-ready summary

Built an open-source video reverse-engineering MVP with a vanilla JavaScript frontend, FastAPI analysis API, ffprobe metadata extraction, PySceneDetect shot segmentation, structured storyboard JSON, Docker Compose deployment, and pytest coverage.

## License

MIT
