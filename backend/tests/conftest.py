import os

# Unit tests must never call a real vision provider, even if a local .env exists.
os.environ["VIDEO_PROMPT_VISION_API_KEY"] = ""
