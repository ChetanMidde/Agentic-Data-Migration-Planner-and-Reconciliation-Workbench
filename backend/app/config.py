import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

MAX_SOURCE_RECORDS = 1000
BATCH_SIZE = 50
SOURCE_CSV = BACKEND_DIR / "data" / "source_customers.csv"
SAMPLES_DIR = BACKEND_DIR / "data" / "samples"
WEBSITE_DIR = BACKEND_DIR.parent / "frontend" / "dist"
TARGET_CSV = BACKEND_DIR / "data" / "target_customers_existing.csv"


def db_path() -> Path:
    raw = os.getenv("DATAFLOW_DB_PATH") or "data/dataflow.db"
    path = Path(raw)
    return path if path.is_absolute() else BACKEND_DIR / path


def app_password() -> str | None:
    return (os.getenv("APP_PASSWORD") or "").strip() or None


def is_hosted() -> bool:
    return os.getenv("RENDER") == "true"


def openai_api_key() -> str | None:
    return (os.getenv("OPENAI_API_KEY") or "").strip() or None


def openai_model() -> str:
    return (os.getenv("OPENAI_MODEL") or "").strip() or "gpt-6.1-terra"


def gemini_api_key() -> str | None:
    return (os.getenv("GEMINI_API_KEY") or "").strip() or None


def gemini_model() -> str:
    return (os.getenv("GEMINI_MODEL") or "").strip() or "gemini-3.8-flash"


def gemini_fallback_models() -> list[str]:
    raw = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite")
    return [m.strip() for m in raw.split(",") if m.strip()]


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173"
    return [o.strip() for o in raw.split(",") if o.strip()]
