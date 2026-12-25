import json

from .. import datasets, plans
from ..db import audit, now, transaction
from ..errors import AppError
from . import model, rules
from .tools import Toolbox

NOTES = {"local": "Proposed by the trained model", "rules": "Proposed by the rule-based planner"}


def propose(conn, migration_id: int, planner: str, actor: str) -> dict:
    plans.ensure_editable(plans.get_migration(conn, migration_id))
    current = plans.current_version(conn, migration_id)
    base = current["version"] if current else 0
    toolbox = Toolbox(datasets.for_migration(conn, migration_id))
    trained = planner == "local"
    model_name, started = model.load()["name"] if trained else None, now()

    def record(status, version_id=None, error=None):
        conn.execute(
            """INSERT INTO agent_runs (migration_id, plan_version_id, planner, model, status, steps_json, error,
               started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (migration_id, version_id, planner, model_name, status, json.dumps(toolbox.steps), error, started, now()))

    try:
        rules.run(toolbox, model.choose if trained else rules.match_by_name)
    except Exception as exc:
        with transaction(conn):
            record("failed", error=str(exc))
            audit(conn, migration_id, "planning_failed", actor, {"planner": planner, "error": str(exc)})
        raise AppError(500, "planning_failed", f"No plan was created. {exc}") from exc
    with transaction(conn):
        version = plans.add_version(conn, migration_id, toolbox.plan, planner, actor, model=model_name,
                                    note=NOTES[planner], base_version=base)
        record("succeeded", version["id"])
    return version
