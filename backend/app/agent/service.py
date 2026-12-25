import json

from .. import config, datasets, plans
from ..db import audit, now, transaction
from ..errors import AppError
from . import gemini, openai, rules
from .tools import Toolbox


def propose(conn, migration_id: int, planner: str, actor: str, client=None) -> dict:
    plans.ensure_editable(plans.get_migration(conn, migration_id))
    current = plans.current_version(conn, migration_id)
    base = current["version"] if current else 0
    toolbox = Toolbox(datasets.for_migration(conn, migration_id))
    model, started = None, now()

    def record(status, version_id=None, error=None):
        conn.execute(
            """INSERT INTO agent_runs (migration_id, plan_version_id, planner, model, status, steps_json, error,
               started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (migration_id, version_id, planner, model, status, json.dumps(toolbox.steps), error, started, now()))

    try:
        if planner == "gemini":
            model = config.gemini_model()
            model = gemini.run(toolbox, plans.list_answers(conn, migration_id), client)
        elif planner == "openai":
            model = config.openai_model()
            openai.run(toolbox, plans.list_answers(conn, migration_id), client)
        else:
            rules.run(toolbox)
    except AppError as exc:
        with transaction(conn):
            record("failed", error=exc.message)
            audit(conn, migration_id, "planning_failed", actor, {"planner": planner, "error": exc.message})
        raise
    with transaction(conn):
        note = {"gemini": "Proposed by the Gemini agent", "openai": "Proposed by the ChatGPT agent",
                "rules": "Proposed by the rule-based planner"}[planner]
        if planner == "gemini" and model != config.gemini_model():
            note += f" using the fallback model, because {config.gemini_model()} was unavailable"
        version = plans.add_version(conn, migration_id, toolbox.plan, planner, actor, model=model, note=note,
                                    base_version=base)
        record("succeeded", version["id"])
    return version
