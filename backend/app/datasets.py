import csv
import io
import json
from dataclasses import dataclass

from . import config
from .catalog import SOURCE_FIELDS, SOURCE_SCHEMA
from .db import audit, now, transaction
from .errors import AppError, not_found

MAX_BYTES = 5_000_000
MAX_COLUMNS = 50
MAX_COLUMN_NAME = 100
RECORD_ID = "source_record_id"


@dataclass
class Source:
    schema: dict
    rows: list[dict]

    @property
    def fields(self) -> dict[str, dict]:
        return {f["name"]: f for f in self.schema["fields"]}


def _bad(message: str) -> AppError:
    return AppError(422, "invalid_csv", message)


def parse_csv(raw: bytes) -> tuple[list[str], list[tuple[str, dict]]]:
    if len(raw) > MAX_BYTES:
        raise AppError(413, "file_too_large", f"The file is larger than {MAX_BYTES // 1_000_000} MB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1252")
        except UnicodeDecodeError:
            raise _bad("The file is not readable text. Save it as CSV UTF-8 and try again.") from None
    if "\x00" in text:
        raise _bad("This is not a CSV file. In Excel, use Save As and choose CSV UTF-8.")
    header_line = text.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t|", key=header_line.count)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        lines = [(reader.line_num, r) for r in reader if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise _bad(f"The CSV cannot be read near line {reader.line_num}: {exc}.") from None
    if len(lines) < 2:
        raise _bad("The file needs a header row and at least one record.")

    columns = [c.strip() for c in lines[0][1]]
    if not all(columns):
        raise _bad(f"Column {columns.index('') + 1} has no name in the header row.")
    repeated = sorted({c for c in columns if columns.count(c) > 1})
    if repeated:
        raise _bad(f"Column names must be unique. Repeated: {', '.join(repeated)}.")
    if len(columns) > MAX_COLUMNS or max(map(len, columns)) > MAX_COLUMN_NAME:
        raise _bad(f"The limit is {MAX_COLUMNS} columns with names of up to {MAX_COLUMN_NAME} characters.")
    if columns == [RECORD_ID]:
        raise _bad(f"The file has no columns besides {RECORD_ID}.")
    records = lines[1:]
    if len(records) > config.MAX_SOURCE_RECORDS:
        raise AppError(422, "dataset_too_large",
                       f"The file has {len(records)} records; the limit is {config.MAX_SOURCE_RECORDS}.")
    out, seen = [], set()
    for n, (line, cells) in enumerate(records, 1):
        if len(cells) != len(columns):
            raise _bad(f"Line {line} has {len(cells)} values, but the header has {len(columns)} columns.")
        values = dict(zip(columns, cells))
        record_id = values.pop(RECORD_ID, f"ROW-{n:04d}").strip()
        if not record_id or record_id in seen:
            raise _bad(f"Line {line}: {RECORD_ID} must be filled in and unique.")
        seen.add(record_id)
        out.append((record_id, values))
    return [c for c in columns if c != RECORD_ID], out


def insert(conn, columns, records, name: str, actor: str, sample_key: str | None = None) -> int:
    dataset_id = conn.execute(
        "INSERT INTO datasets (name, columns_json, created_by, created_at, sample_key) VALUES (?,?,?,?,?)",
        (name, json.dumps(columns), actor, now(), sample_key)).lastrowid
    conn.executemany(
        "INSERT INTO dataset_records (dataset_id, seq, source_record_id, values_json) VALUES (?,?,?,?)",
        [(dataset_id, n, rid, json.dumps(values)) for n, (rid, values) in enumerate(records, 1)])
    return dataset_id


def create(conn, raw: bytes, file_name: str, actor: str) -> int:
    columns, records = parse_csv(raw)
    with transaction(conn):
        dataset_id = insert(conn, columns, records, file_name, actor)
        _activate(conn, dataset_id)
        audit(conn, None, "source_uploaded", actor,
              {"file": file_name, "records": len(records), "columns": len(columns)})
    return dataset_id


def _activate(conn, dataset_id: int | None) -> None:
    conn.execute("UPDATE datasets SET is_active = (id IS ?)", (dataset_id,))


def select(conn, dataset_id: int | None, actor: str) -> None:
    with transaction(conn):
        name = _schema(conn, dataset_id)["name"]
        _activate(conn, dataset_id)
        audit(conn, None, "source_selected", actor, {"source": name})


def active_id(conn) -> int | None:
    row = conn.execute("SELECT id FROM datasets WHERE is_active = 1").fetchone()
    return row[0] if row else None


def _schema(conn, dataset_id: int | None) -> dict:
    if dataset_id is None:
        return SOURCE_SCHEMA
    row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if row is None:
        raise not_found(f"Dataset {dataset_id}")
    origin = "Supplied sample" if row["sample_key"] else f"Uploaded by {row['created_by']}"
    return {"name": row["name"], "description": f"{origin}. Every column is read as text.",
            "record_id": RECORD_ID,
            "fields": [{"name": c, "type": "string", "description": ""} for c in json.loads(row["columns_json"])]}


def load(conn, dataset_id: int | None) -> Source:
    schema = _schema(conn, dataset_id)
    if dataset_id is None:
        sql = f"SELECT {RECORD_ID}, {','.join(SOURCE_FIELDS)} FROM source_customers ORDER BY seq"
        return Source(schema, [dict(r) for r in conn.execute(sql)])
    return Source(schema, [{RECORD_ID: r[0], **json.loads(r[1])} for r in conn.execute(
        "SELECT source_record_id, values_json FROM dataset_records WHERE dataset_id = ? ORDER BY seq", (dataset_id,))])


def for_migration(conn, migration_id: int) -> Source:
    row = conn.execute("SELECT dataset_id FROM migrations WHERE id = ?", (migration_id,)).fetchone()
    if row is None:
        raise not_found(f"Migration {migration_id}")
    return load(conn, row[0])


def listing(conn) -> list[dict]:
    active = active_id(conn)
    sample = conn.execute("SELECT COUNT(*) FROM source_customers").fetchone()[0]
    stored = conn.execute(
        """SELECT d.id, d.name, d.created_at, d.sample_key IS NOT NULL AS is_sample, COUNT(r.seq) AS record_count
           FROM datasets d JOIN dataset_records r ON r.dataset_id = d.id
           GROUP BY d.id ORDER BY is_sample DESC, CASE WHEN d.sample_key IS NULL THEN -d.id ELSE d.id END""")
    return [{"id": None, "name": SOURCE_SCHEMA["name"], "created_at": None, "record_count": sample,
             "is_sample": True, "is_active": active is None},
            *({**dict(d), "is_sample": bool(d["is_sample"]), "is_active": d["id"] == active} for d in stored)]
