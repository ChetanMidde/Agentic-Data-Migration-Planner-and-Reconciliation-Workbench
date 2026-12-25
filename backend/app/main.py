import json
from contextlib import asynccontextmanager
from sqlite3 import Connection
from typing import Annotated, Literal

from fastapi import Body, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config, datasets, engine, execution, plans, seed
from .agent import service as agent
from .catalog import SOURCE_SCHEMA, TARGET_FIELDS, TARGET_SCHEMA
from .db import connect, get_conn
from .errors import AppError, not_found
from .schemas import (ActorOnly, ActorVersion, Answer, CreateMigration, Decision, EditPlan, Execute, ProposePlan, Rollback,
                      SelectSource, ValidateMappings)
from .transforms import CATALOG, SUPPORTED_TYPES
from .web import HEALTH_PATH, PasswordGate, Website, require_password_online

Conn = Annotated[Connection, Depends(get_conn)]


@asynccontextmanager
async def lifespan(_: FastAPI):
    require_password_online()
    conn = connect()
    try:
        seed.ensure_seeded(conn)
        execution.recover_interrupted(conn)
    finally:
        conn.close()
    yield


app = FastAPI(title="DataFlow AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.cors_origins(), allow_methods=["*"], allow_headers=["*"])
app.add_middleware(PasswordGate)


@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError):
    return JSONResponse({"code": exc.code, "message": exc.message, "details": exc.details}, exc.status)


@app.exception_handler(RequestValidationError)
async def handle_validation(_: Request, exc: RequestValidationError):
    errors = exc.errors()
    if any(e["type"] in ("union_tag_invalid", "union_tag_not_found") for e in errors):
        return JSONResponse({"code": "unsupported_transformation",
                             "message": f"Unsupported transformation. Allowed: {', '.join(SUPPORTED_TYPES)}.",
                             "details": None}, 422)
    message = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in errors[:5])
    return JSONResponse({"code": "invalid_request", "message": message, "details": None}, 422)


def rows(cursor) -> list[dict]:
    out = []
    for r in cursor:
        d = dict(r)
        for key in [k for k in d if k.endswith("_json")]:
            d[key.removesuffix("_json")] = json.loads(d.pop(key))
        out.append(d)
    return out


def one(cursor) -> dict | None:
    found = rows(cursor)
    return found[0] if found else None


RUN_COLUMNS = """r.id, r.migration_id, v.version AS plan_version, r.attempt, r.status, r.total, r.inserted,
    r.quarantined, r.skipped, r.batches_committed, r.error, r.triggered_by, r.started_at, r.finished_at"""
RUNS = f"SELECT {RUN_COLUMNS} FROM execution_runs r JOIN plan_versions v ON v.id = r.plan_version_id"


@app.get("/api/config")
def get_config():
    return {"openai_configured": config.openai_api_key() is not None, "openai_model": config.openai_model(),
            "gemini_configured": config.gemini_api_key() is not None, "gemini_model": config.gemini_model(),
            "batch_size": config.BATCH_SIZE, "max_source_records": config.MAX_SOURCE_RECORDS}


@app.get("/api/schemas")
def get_schemas(conn: Conn):
    source = datasets.load(conn, datasets.active_id(conn))
    count = conn.execute("SELECT COUNT(*) FROM target_customers").fetchone()[0]
    return {"source": {**source.schema, "record_count": len(source.rows)},
            "target": {**TARGET_SCHEMA, "record_count": count}, "transformations": CATALOG}


@app.get("/api/sources")
def list_sources(conn: Conn):
    return datasets.listing(conn)


@app.post("/api/sources", status_code=201)
def upload_source(conn: Conn, file_name: Annotated[str, Query(min_length=1, max_length=200)],
                  actor: Annotated[str, Query(min_length=1, max_length=120)],
                  raw: Annotated[bytes, Body(media_type="text/csv")] = b""):
    datasets.create(conn, raw, file_name, actor)
    return datasets.listing(conn)


@app.post("/api/sources/select")
def select_source(body: SelectSource, conn: Conn):
    datasets.select(conn, body.dataset_id, body.actor)
    return datasets.listing(conn)


@app.get("/api/records/{side}")
def get_records(conn: Conn, side: Literal["source", "target"], offset: Annotated[int, Query(ge=0)] = 0,
                limit: Annotated[int, Query(ge=1, le=100)] = 15):
    if side == "source":
        records = datasets.load(conn, datasets.active_id(conn)).rows
    else:
        records = rows(conn.execute(f"SELECT row_id, {','.join(TARGET_FIELDS)} FROM target_customers ORDER BY row_id"))
    return {"total": len(records), "records": records[offset:offset + limit]}


@app.get("/api/profile")
def get_profile(conn: Conn):
    toolbox = agent.Toolbox(datasets.load(conn, datasets.active_id(conn)))
    return [toolbox.call("profile_source_field", {"field": f}) for f in toolbox.fields]


@app.get("/api/dashboard")
def dashboard(conn: Conn):
    migrations = list_migrations(conn)
    errors: dict[str, int] = {}
    for q in rows(conn.execute("""SELECT q.errors_json FROM quarantine q JOIN migrations m ON m.id = q.migration_id
                                  WHERE m.status != 'rolled_back'""")):
        for e in q["errors"]:
            errors[e["code"]] = errors.get(e["code"], 0) + 1
    return {
        "source_records": len(datasets.load(conn, datasets.active_id(conn)).rows),
        "target_records": conn.execute("SELECT COUNT(*) FROM target_customers").fetchone()[0],
        "awaiting_approval": sum(m["status"] == "pending_approval" for m in migrations),
        "open_quarantine": sum(m["quarantined"] for m in migrations if m["status"] != "rolled_back"),
        "migrations": migrations, "errors_by_code": errors,
        "recent_events": rows(conn.execute(
            """SELECT e.*, m.name AS migration_name FROM audit_events e LEFT JOIN migrations m ON m.id = e.migration_id
               ORDER BY e.id DESC LIMIT 8""")),
    }


MIGRATION_SQL = f"""
SELECT m.*,
  COALESCE((SELECT name FROM datasets WHERE id = m.dataset_id), '{SOURCE_SCHEMA["name"]}') AS source_name,
  (SELECT MAX(version) FROM plan_versions WHERE migration_id = m.id) AS current_version,
  (SELECT COUNT(*) FROM migration_ledger WHERE migration_id = m.id AND rolled_back_at IS NULL) AS inserted,
  (SELECT COUNT(*) FROM quarantine WHERE migration_id = m.id) AS quarantined,
  (SELECT COUNT(*) FROM quarantine WHERE migration_id = m.id AND is_duplicate = 1) AS duplicates,
  (SELECT COUNT(*) FROM execution_runs WHERE migration_id = m.id) AS attempts,
  (SELECT status FROM reconciliation_reports WHERE migration_id = m.id ORDER BY id DESC LIMIT 1) AS reconciliation
FROM migrations m"""


@app.get("/api/migrations")
def list_migrations(conn: Conn):
    return rows(conn.execute(f"{MIGRATION_SQL} ORDER BY m.id DESC"))


@app.post("/api/migrations", status_code=201)
def create_migration(body: CreateMigration, conn: Conn):
    return get_migration(plans.create_migration(conn, body.name, body.actor), conn)


@app.get("/api/migrations/{mid}")
def get_migration(mid: int, conn: Conn):
    migration = one(conn.execute(f"{MIGRATION_SQL} WHERE m.id = ?", (mid,)))
    if migration is None:
        raise not_found(f"Migration {mid}")
    plan = plans.current_version(conn, mid)
    source = datasets.for_migration(conn, mid)
    if plan:
        plan["issues"] = engine.check_mappings(plans.PlanContent(**plan["content"]).mappings, source.fields)
    return {**migration, "source_count": len(source.rows), "source_fields": source.schema["fields"], "plan": plan, "answers": plans.list_answers(conn, mid)}


@app.post("/api/migrations/{mid}/propose")
def propose_plan(mid: int, body: ProposePlan, conn: Conn):
    agent.propose(conn, mid, body.planner, body.actor)
    return get_migration(mid, conn)


@app.get("/api/migrations/{mid}/agent-runs")
def agent_runs(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return rows(conn.execute(
        """SELECT a.*, v.version AS plan_version FROM agent_runs a LEFT JOIN plan_versions v ON v.id = a.plan_version_id
           WHERE a.migration_id = ? ORDER BY a.id DESC""", (mid,)))


@app.post("/api/migrations/{mid}/validate")
def validate_mappings(mid: int, body: ValidateMappings, conn: Conn):
    issues = engine.check_mappings(body.mappings, datasets.for_migration(conn, mid).fields)
    return {"valid": not engine.blocking(issues), "issues": issues}


@app.get("/api/migrations/{mid}/versions")
def versions(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return plans.list_versions(conn, mid)


@app.post("/api/migrations/{mid}/versions", status_code=201)
def edit_plan(mid: int, body: EditPlan, conn: Conn):
    plans.edit_plan(conn, mid, body.base_version, body.mappings, body.change_note, body.actor)
    return get_migration(mid, conn)


@app.post("/api/migrations/{mid}/decision")
def decide(mid: int, body: Decision, conn: Conn):
    plans.decide(conn, mid, body)
    return get_migration(mid, conn)


@app.post("/api/migrations/{mid}/answers")
def answer(mid: int, body: Answer, conn: Conn):
    plans.answer_question(conn, mid, body.question, body.answer, body.actor)
    return get_migration(mid, conn)


@app.post("/api/migrations/{mid}/dry-run")
def run_dry_run(mid: int, body: ActorVersion, conn: Conn):
    execution.dry_run(conn, mid, body.version, body.actor)
    return latest_dry_run(mid, conn)


@app.get("/api/migrations/{mid}/dry-run")
def latest_dry_run(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return one(conn.execute("SELECT * FROM dry_runs WHERE migration_id = ? ORDER BY id DESC LIMIT 1", (mid,)))


@app.post("/api/migrations/{mid}/execute")
def execute(mid: int, body: Execute, conn: Conn):
    run_id = execution.execute(conn, mid, body.version, body.actor, body.simulate_failure_after_batches)
    return one(conn.execute(f"{RUNS} WHERE r.id = ?", (run_id,)))


@app.get("/api/migrations/{mid}/runs")
def runs(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return rows(conn.execute(f"{RUNS} WHERE r.migration_id = ? ORDER BY r.attempt DESC", (mid,)))


@app.get("/api/migrations/{mid}/quarantine")
def quarantine(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return rows(conn.execute("SELECT * FROM quarantine WHERE migration_id = ? ORDER BY source_record_id", (mid,)))


@app.post("/api/migrations/{mid}/reconcile")
def reconcile(mid: int, body: ActorOnly, conn: Conn):
    execution.reconcile(conn, mid, body.actor)
    return latest_reconciliation(mid, conn)


@app.get("/api/migrations/{mid}/reconciliation")
def latest_reconciliation(mid: int, conn: Conn):
    plans.get_migration(conn, mid)
    return one(conn.execute(
        "SELECT * FROM reconciliation_reports WHERE migration_id = ? ORDER BY id DESC LIMIT 1", (mid,)))


@app.post("/api/migrations/{mid}/rollback")
def rollback(mid: int, body: Rollback, conn: Conn):
    execution.rollback(conn, mid, body.actor, body.reason)
    return get_migration(mid, conn)


@app.get("/api/history")
def history(conn: Conn, migration_id: int | None = None):
    where, args = ("WHERE m.id = ?", (migration_id,)) if migration_id else ("", ())
    return {
        "events": rows(conn.execute(
            f"""SELECT e.*, m.name AS migration_name FROM audit_events e LEFT JOIN migrations m ON m.id = e.migration_id
                {where} ORDER BY e.id DESC LIMIT 500""", args)),
        "runs": rows(conn.execute(
            f"""SELECT {RUN_COLUMNS}, m.name AS migration_name FROM execution_runs r
                JOIN plan_versions v ON v.id = r.plan_version_id JOIN migrations m ON m.id = r.migration_id
                {where} ORDER BY r.id DESC""", args)),
        "approvals": rows(conn.execute(
            f"""SELECT a.*, v.version AS plan_version, m.name AS migration_name FROM approvals a
                JOIN plan_versions v ON v.id = a.plan_version_id JOIN migrations m ON m.id = a.migration_id
                {where} ORDER BY a.id DESC""", args)),
        "rollbacks": rows(conn.execute(
            f"""SELECT b.*, m.name AS migration_name FROM rollbacks b JOIN migrations m ON m.id = b.migration_id
                {where} ORDER BY b.id DESC""", args)),
    }


@app.get(HEALTH_PATH, include_in_schema=False)
def health():
    return {"status": "ok"}


if config.WEBSITE_DIR.is_dir():
    app.mount("/", Website(directory=config.WEBSITE_DIR, html=True))
