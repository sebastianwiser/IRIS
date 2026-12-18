"""Configuration: reuse the repository's existing OpenAI key and models."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT.parent / '.env')
DB_PATH = PROJECT / 'data' / 'skis.sqlite3'
# `or` treats a blank value in .env the same as a missing one.
VISION_MODEL = os.getenv('SKI_VISION_MODEL') or 'gpt-6.3-astra'
CHAT_MODEL = os.getenv('OPENAI_CHAT_MODEL') or 'gpt-6-luna'
