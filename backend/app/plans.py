import json

from . import datasets, engine
from .db import audit, now, transaction
from .errors import AppError, conflict, not_found
from .schemas import PlanContent

EDITABLE = {"draft", "pending_approval", "approved", "rejected"}


def get_migration(conn, migration_id: int) -> dict:
    row = conn.execute("SELECT * FROM migrations WHERE id = ?", (migration_id,)).fetchone()
    if row is None:
        raise not_found(f"Migration {migration_id}")
    return dict(row)


def set_status(conn, migration_id: int, status: str) -> None:
    conn.execute("UPDATE migrations SET status = ?, updated_at = ? WHERE id = ?", (status, now(), migration_id))


def create_migration(conn, name: str, actor: str) -> int:
    with transaction(conn):
        ts = now()
        mid = conn.execute(
            "INSERT INTO migrations (name, status, created_by, created_at, updated_at, dataset_id) VALUES (?,?,?,?,?,?)",
            (name, "draft", actor, ts, ts, datasets.active_id(conn))).lastrowid
        audit(conn, mid, "migration_created", actor, {"name": name})
    return mid


def _version_dict(row, current: int) -> dict:
    d = dict(row)
    d["content"] = json.loads(d.pop("content_json"))
    d["is_current"] = d["version"] == current
    decision = d.pop("decision")
    d["approval"] = None
    if decision:
        d["approval"] = {"decision": decision, "reviewer": d["reviewer"], "comment": d["comment"],
                         "decided_at": d["decided_at"], "plan_hash": d["approved_hash"]}
    for key in ("reviewer", "comment", "decided_at", "approved_hash"):
        d.pop(key)
    d["status"] = (decision or "pending") if d["is_current"] else "superseded"
    return d


def list_versions(conn, migration_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT v.*, a.decision, a.reviewer, a.comment, a.decided_at, a.plan_hash AS approved_hash
           FROM plan_versions v LEFT JOIN approvals a ON a.plan_version_id = v.id
           WHERE v.migration_id = ? ORDER BY v.version DESC""", (migration_id,)).fetchall()
    return [_version_dict(r, rows[0]["version"]) for r in rows]


def current_version(conn, migration_id: int) -> dict | None:
    versions = list_versions(conn, migration_id)
    return versions[0] if versions else None


def ensure_editable(migration: dict) -> None:
    if migration["status"] not in EDITABLE:
        raise conflict("plan_locked", f"The plan cannot change while the migration is '{migration['status']}'. "
                       "Roll back and start a new migration to use a different plan.")


def add_version(conn, migration_id: int, content: PlanContent, origin: str, actor: str, *,
                model: str | None = None, note: str = "", base_version: int | None = None) -> dict:
    ensure_editable(get_migration(conn, migration_id))
    current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM plan_versions WHERE migration_id = ?",
                           (migration_id,)).fetchone()[0]
    if base_version is not None and base_version != current:
        raise conflict("stale_version", f"You edited version {base_version}, but the current version is {current}. "
                       "Reload and apply your edits again.")
    data = content.model_dump()
    cur = conn.execute(
        """INSERT INTO plan_versions (migration_id, version, content_json, content_hash, origin, model,
           change_note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (migration_id, current + 1, json.dumps(data), engine.canonical_hash(data), origin, model, note, actor, now()))
    set_status(conn, migration_id, "pending_approval")
    audit(conn, migration_id, "plan_version_created", actor,
          {"version": current + 1, "origin": origin, "model": model, "note": note,
           "hash": engine.canonical_hash(data)})
    return {"id": cur.lastrowid, "version": current + 1}


def edit_plan(conn, migration_id: int, base_version: int, mappings, note: str, actor: str) -> dict:
    with transaction(conn):
        get_migration(conn, migration_id)
        base = current_version(conn, migration_id)
        if base is None:
            raise conflict("no_plan", "Generate a plan before editing mappings.")
        content = PlanContent(**{**base["content"], "mappings": [m.model_dump() for m in mappings]})
        if base_version == base["version"] and engine.canonical_hash(content.model_dump()) == base["content_hash"]:
            raise conflict("no_changes", "The mappings are identical to the current version.")
        return add_version(conn, migration_id, content, "user", actor, note=note, base_version=base_version)


def decide(conn, migration_id: int, body) -> None:
    with transaction(conn):
        migration = get_migration(conn, migration_id)
        ensure_editable(migration)
        current = current_version(conn, migration_id)
        if current is None:
            raise conflict("no_plan", "There is no plan to review.")
        if body.version != current["version"] or body.plan_hash != current["content_hash"]:
            raise conflict("stale_version", f"Version {body.version} is not the current plan "
                           f"(version {current['version']}). Review the current version.")
        if current["approval"]:
            raise conflict("already_decided", f"Version {body.version} was already {current['approval']['decision']}.")
        if body.decision == "approved":
            errors = engine.blocking(engine.check_mappings(
                PlanContent(**current["content"]).mappings, datasets.for_migration(conn, migration_id).fields))
            if errors:
                raise AppError(422, "plan_invalid", "This plan has blocking errors and cannot be approved.", errors)
        conn.execute(
            """INSERT INTO approvals (migration_id, plan_version_id, plan_hash, decision, reviewer, comment, decided_at)
               VALUES (?,?,?,?,?,?,?)""",
            (migration_id, current["id"], current["content_hash"], body.decision, body.reviewer, body.comment, now()))
        set_status(conn, migration_id, body.decision)
        audit(conn, migration_id, f"plan_{body.decision}", body.reviewer,
              {"version": body.version, "hash": current["content_hash"], "comment": body.comment})


def require_approved(conn, migration_id: int, version: int) -> tuple[dict, PlanContent]:
    get_migration(conn, migration_id)
    current = current_version(conn, migration_id)
    if current is None:
        raise conflict("not_approved", "There is no approved plan. Generate and approve a plan first.")
    if version != current["version"]:
        raise conflict("stale_version", f"Version {version} is not the current plan (version {current['version']}).")
    approval = current["approval"]
    if not approval or approval["decision"] != "approved":
        raise conflict("not_approved", f"Plan version {version} has not been approved.")
    content = PlanContent(**current["content"])
    if not approval["plan_hash"] == current["content_hash"] == engine.canonical_hash(content.model_dump()):
        raise conflict("hash_mismatch", "The plan content does not match the approved hash.")
    return current, content


def answer_question(conn, migration_id: int, question: str, answer: str, actor: str) -> None:
    with transaction(conn):
        get_migration(conn, migration_id)
        current = current_version(conn, migration_id)
        questions = [q["question"] for q in current["content"]["clarification_questions"]] if current else []
        if question not in questions:
            raise not_found("That clarification question")
        conn.execute(
            """INSERT INTO clarification_answers VALUES (?,?,?,?,?)
               ON CONFLICT (migration_id, question) DO UPDATE SET answer = excluded.answer,
               answered_by = excluded.answered_by, answered_at = excluded.answered_at""",
            (migration_id, question, answer, actor, now()))
        audit(conn, migration_id, "question_answered", actor, {"question": question, "answer": answer})


def list_answers(conn, migration_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT question, answer, answered_by, answered_at FROM clarification_answers WHERE migration_id = ?",
        (migration_id,))]
