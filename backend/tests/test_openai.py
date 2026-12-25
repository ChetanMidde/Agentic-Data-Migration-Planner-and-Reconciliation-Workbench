import sqlite3

import httpx2
import pytest

from app import db
from app.errors import AppError

from .conftest import ACTOR
from .test_agent import calls, error, propose, submission


def test_openai_plan_is_saved_with_provenance_and_can_be_approved(flow, propose):
    good = submission(flow)
    m, sent = propose(calls(("inspect_source_schema", {}), ("run_sql", {"q": "x"}), ("list_transformations", "{bad")),
                      error(503, "busy"), calls(("submit_plan", good)))
    assert (m["plan"]["origin"], m["plan"]["model"]) == ("openai", "gpt-test")
    replay = sent[-1]["input"]
    assert [i.get("type") for i in replay[1:]] == ["reasoning"] + ["function_call"] * 3 + ["function_call_output"] * 3
    assert "does not exist" in replay[6]["output"] and "not a JSON object" in replay[7]["output"]
    assert sent[0]["store"] is False and sent[0]["tool_choice"] == "required"
    assert flow.decide(m)["status"] == "approved"


@pytest.mark.parametrize("response,message", [
    (error(401, "invalid_api_key"), "rejected the API key"), (error(429, "insufficient_quota"), "no API credit"),
    (error(429, "credit_balance_exhausted"), "no API credit"),
    (error(404, "model_not_found"), "model_not_found"), (httpx2.Response(200, json={"output": []}), "no tool call"),
])
def test_openai_failure_is_explained_and_not_replaced(propose, sql, response, message):
    with pytest.raises(AppError, match=message):
        propose(response)
    assert not sql("SELECT 1 FROM plan_versions")
    assert sql("SELECT status FROM agent_runs")[0][0] == "failed"


def test_openai_without_key_is_a_clear_error(flow):
    m = flow.post("", 201, name="x", actor=ACTOR)
    assert flow.post(f"/{m['id']}/propose", 409, actor=ACTOR, planner="openai")["code"] == "openai_not_configured"


def test_existing_database_is_upgraded_without_losing_plans(client, flow, tmp_path):
    m = flow.approved()
    raw = sqlite3.connect(tmp_path / "test.db")
    sql = raw.execute("SELECT sql FROM sqlite_master WHERE name = 'plan_versions'").fetchone()[0]
    raw.executescript("PRAGMA foreign_keys=OFF; CREATE TABLE keep AS SELECT * FROM plan_versions; DROP TABLE plan_versions;"
                      + sql.replace("'openai',", "") + "; INSERT INTO plan_versions SELECT * FROM keep; DROP TABLE keep;")
    raw.close()
    conn = db.connect()
    db.init_schema(conn)
    assert "'openai'" in conn.execute("SELECT sql FROM sqlite_master WHERE name = 'plan_versions'").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE plan_versions SET model = 'x'")
    conn.close()
    assert flow.get(f"/{m['id']}")["plan"] == m["plan"]
    assert flow.execute(m)["inserted"] == 274
