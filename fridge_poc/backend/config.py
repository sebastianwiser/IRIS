"""Configuration shared by the API and scan service."""
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = PROJECT_DIR.parent
load_dotenv(REPO_DIR / ".env")

MODEL = os.getenv("FRIDGE_VISION_MODEL") or "gpt-6.3-astra"
PROMPT_VERSION = "initial-scan-v5"
PROMPT_PATH = PROJECT_DIR / "prompts" / "initial_scan.txt"
RETAKE_PATH = PROJECT_DIR / "prompts" / "retake.txt"
RETAKE_VERSION = PROMPT_VERSION + "+retake-v1"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000

# Chat uses only the saved text. Keep its cost and model independent of vision.
CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL") or "gpt-6-luna"
CHAT_PROMPT = PROJECT_DIR / "prompts" / "chat.txt"
CHAT_INPUT_LIMIT = int(os.getenv("CHAT_INPUT_LIMIT", "10000"))
# Model/tool turns per run. Analytics needs room to read, search, estimate and answer.
COORDINATOR_MAX_TURNS = 6
ANALYTICS_MAX_TURNS = 6
RECIPE_MAX_TURNS = 8


def openai_api_key():
    """Read at call time; the browser never receives the key."""
    return os.getenv("OPENAI_API_KEY", "")
