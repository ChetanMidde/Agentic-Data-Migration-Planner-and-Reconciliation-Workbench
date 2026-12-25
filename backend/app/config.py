import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent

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


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173"
    return [o.strip() for o in raw.split(",") if o.strip()]
