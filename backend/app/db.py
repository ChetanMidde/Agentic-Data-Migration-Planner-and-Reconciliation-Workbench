import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS source_customers (
    source_record_id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL UNIQUE,
    cust_id TEXT, full_name TEXT, email_addr TEXT, phone_no TEXT, age TEXT,
    signup_dt TEXT, country_cd TEXT, zip INTEGER, acct_status TEXT,
    loyalty_pts TEXT, notes TEXT
);
CREATE TRIGGER IF NOT EXISTS source_row_cap BEFORE INSERT ON source_customers
WHEN (SELECT COUNT(*) FROM source_customers) >= {config.MAX_SOURCE_RECORDS}
BEGIN SELECT RAISE(ABORT, 'source dataset is limited to {config.MAX_SOURCE_RECORDS} records'); END;

CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    columns_json TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sample_key TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS dataset_records (
    dataset_id INTEGER NOT NULL REFERENCES datasets(id),
    seq INTEGER NOT NULL CHECK (seq BETWEEN 1 AND {config.MAX_SOURCE_RECORDS}),
    source_record_id TEXT NOT NULL,
    values_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, seq),
    UNIQUE (dataset_id, source_record_id)
);
CREATE TRIGGER IF NOT EXISTS dataset_records_immutable BEFORE UPDATE ON dataset_records
BEGIN SELECT RAISE(ABORT, 'uploaded records are immutable'); END;

CREATE TABLE IF NOT EXISTS target_customers (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    age INTEGER CHECK (age IS NULL OR age BETWEEN 0 AND 130),
    signup_date TEXT NOT NULL,
    country_code TEXT NOT NULL CHECK (length(country_code) = 2),
    postal_code TEXT,
    status TEXT NOT NULL CHECK (status IN ('active','inactive','pending')),
    loyalty_points INTEGER,
    customer_segment TEXT NOT NULL CHECK (customer_segment IN ('standard','premium','enterprise'))
);

CREATE TABLE IF NOT EXISTS migrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN
        ('draft','pending_approval','approved','rejected','running','partial','completed','rolled_back')),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    dataset_id INTEGER REFERENCES datasets(id)
);
CREATE TABLE IF NOT EXISTS plan_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    version INTEGER NOT NULL,
    content_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('openai','gemini','rules','user')),
    model TEXT,
    change_note TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (migration_id, version)
);
CREATE TRIGGER IF NOT EXISTS plan_versions_immutable BEFORE UPDATE ON plan_versions
BEGIN SELECT RAISE(ABORT, 'plan versions are immutable'); END;

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    plan_version_id INTEGER NOT NULL UNIQUE REFERENCES plan_versions(id),
    plan_hash TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
    reviewer TEXT NOT NULL,
    comment TEXT,
    decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clarification_answers (
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    answered_by TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    PRIMARY KEY (migration_id, question)
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    plan_version_id INTEGER REFERENCES plan_versions(id),
    planner TEXT NOT NULL,
    model TEXT,
    status TEXT NOT NULL CHECK (status IN ('succeeded','failed')),
    steps_json TEXT NOT NULL,
    error TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dry_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    plan_version_id INTEGER NOT NULL REFERENCES plan_versions(id),
    summary_json TEXT NOT NULL,
    records_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execution_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    plan_version_id INTEGER NOT NULL REFERENCES plan_versions(id),
    attempt INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','completed','failed','interrupted')),
    total INTEGER NOT NULL DEFAULT 0,
    inserted INTEGER NOT NULL DEFAULT 0,
    quarantined INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    batches_committed INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    triggered_by TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    baseline_json TEXT NOT NULL,
    baseline_checksum TEXT NOT NULL,
    UNIQUE (migration_id, attempt)
);
CREATE TABLE IF NOT EXISTS migration_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    source_record_id TEXT NOT NULL,
    run_id INTEGER NOT NULL REFERENCES execution_runs(id),
    target_row_id INTEGER NOT NULL UNIQUE,
    record_hash TEXT NOT NULL,
    inserted_at TEXT NOT NULL,
    rolled_back_at TEXT,
    UNIQUE (migration_id, source_record_id)
);
CREATE TABLE IF NOT EXISTS quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    source_record_id TEXT NOT NULL,
    run_id INTEGER NOT NULL REFERENCES execution_runs(id),
    is_duplicate INTEGER NOT NULL,
    source_json TEXT NOT NULL,
    errors_json TEXT NOT NULL,
    quarantined_at TEXT NOT NULL,
    UNIQUE (migration_id, source_record_id)
);
CREATE TABLE IF NOT EXISTS reconciliation_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL REFERENCES migrations(id),
    run_id INTEGER NOT NULL REFERENCES execution_runs(id),
    status TEXT NOT NULL CHECK (status IN ('matched','mismatched')),
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rollbacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER NOT NULL UNIQUE REFERENCES migrations(id),
    rows_deleted INTEGER NOT NULL,
    rows_already_absent INTEGER NOT NULL,
    checksum_before TEXT NOT NULL,
    checksum_after TEXT NOT NULL,
    original_checksum TEXT NOT NULL,
    reason TEXT NOT NULL,
    performed_by TEXT NOT NULL,
    performed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_id INTEGER REFERENCES migrations(id),
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def get_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def audit(conn, migration_id: int | None, event_type: str, actor: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO audit_events (migration_id, event_type, actor, detail_json, created_at) VALUES (?,?,?,?,?)",
        (migration_id, event_type, actor, json.dumps(detail), now()),
    )


def _allow_openai_origin(conn) -> None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'plan_versions'").fetchone()
    if row is None or "'openai'" in row["sql"]:
        return
    new = row["sql"].replace("plan_versions", "plan_versions_new", 1).replace("('gemini',", "('openai','gemini',", 1)
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with transaction(conn):
            conn.execute(new)
            conn.execute("INSERT INTO plan_versions_new SELECT * FROM plan_versions")
            conn.execute("DROP TABLE plan_versions")
            conn.execute("ALTER TABLE plan_versions_new RENAME TO plan_versions")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Database upgrade failed its integrity check; nothing was changed.")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_schema(conn) -> None:
    conn.execute("PRAGMA journal_mode = WAL")
    _allow_openai_origin(conn)
    conn.executescript(SCHEMA)
    if "dataset_id" not in {r["name"] for r in conn.execute("PRAGMA table_info(migrations)")}:
        conn.execute("ALTER TABLE migrations ADD COLUMN dataset_id INTEGER REFERENCES datasets(id)")
    if "sample_key" not in {r["name"] for r in conn.execute("PRAGMA table_info(datasets)")}:
        conn.execute("ALTER TABLE datasets ADD COLUMN sample_key TEXT")
        conn.execute("CREATE UNIQUE INDEX datasets_sample_key ON datasets (sample_key)")
