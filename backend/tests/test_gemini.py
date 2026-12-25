from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors, types

from app import db, plans
from app.agent import gemini, service
from app.errors import AppError

from .conftest import ACTOR
from .test_agent import submission


class FakeGemini:
    def __init__(self, turns):
        self.turns, self.requests = list(turns), []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, model, contents, config):
        self.requests.append(list(contents))
        self.models_used = [*getattr(self, "models_used", []), model]
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        parts = [types.Part(function_call=types.FunctionCall(id=f"c{i}", name=n, args=a), thought_signature=b"sig")
                 for i, (n, a) in enumerate(turn)]
        return SimpleNamespace(candidates=[SimpleNamespace(content=types.Content(role="model", parts=parts))])


@pytest.fixture
def propose(flow, sql, monkeypatch):
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)

    def run(turns, answers=()):
        m = flow.post("", 201, name="AI", actor=ACTOR)
        fake = FakeGemini(turns)
        conn = db.connect()
        try:
            service.propose(conn, m["id"], "gemini", ACTOR, client=fake)
        finally:
            conn.close()
        return flow.get(f"/{m['id']}"), fake
    return run


def test_gemini_plan_is_saved_with_provenance_and_trace(flow, propose):
    good = submission(flow)
    m, fake = propose([[("inspect_source_schema", {}), ("inspect_target_schema", {})],
                       [("profile_source_field", {"field": "age"})], [("submit_plan", good)]])
    assert m["plan"]["origin"] == "gemini" and m["plan"]["model"] and m["status"] == "pending_approval"
    [run] = flow.get(f"/{m['id']}/agent-runs")
    assert [s["tool"] for s in run["steps"]] == [
        "inspect_source_schema", "inspect_target_schema", "profile_source_field", "submit_plan"]
    model_turn, reply = fake.requests[1][1:3]
    assert model_turn.parts[0].thought_signature == b"sig"
    assert [p.function_response.id for p in reply.parts] == ["c0", "c1"]


def test_agent_cannot_use_unsupported_transformations_or_unknown_tools(flow, propose):
    good = submission(flow)
    bad = {**good, "mappings": [{**good["mappings"][0], "transformations": [{"type": "run_python"}]}]}
    m, fake = propose([[("run_sql", {"q": "DROP TABLE x"})], [("submit_plan", bad)], [("submit_plan", good)]])
    [run] = flow.get(f"/{m['id']}/agent-runs")
    assert [s["ok"] for s in run["steps"]] == [False, False, True]
    assert "does not exist" in fake.requests[1][-1].parts[0].function_response.response["error"]
    assert "run_python" not in str(m["plan"]["content"])


def test_agent_must_fix_incompatible_types(flow, propose):
    good = submission(flow)
    bad = {**good, "mappings": [{**good["mappings"][0], "transformations": [{"type": "direct_copy"}]}]}
    m, fake = propose([[("submit_plan", bad)], [("submit_plan", good)]])
    assert "needs integer" in fake.requests[1][-1].parts[0].function_response.response["error"]
    assert m["plan"]["version"] == 1


def test_gemini_failure_is_reported_not_replaced(flow, propose, sql):
    with pytest.raises(AppError) as e:
        propose([RuntimeError("quota exceeded")])
    assert e.value.code == "gemini_failed"
    assert not sql("SELECT 1 FROM plan_versions")
    assert sql("SELECT status FROM agent_runs")[0][0] == "failed"


OVERLOAD = errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
BUSY = [OVERLOAD] * (1 + len(gemini.RETRY_WAITS))


def test_short_overload_is_retried_on_the_same_model(flow, propose):
    m, fake = propose([OVERLOAD, OVERLOAD, [("submit_plan", submission(flow))]])
    assert len(set(fake.models_used)) == 1 and "fallback" not in m["plan"]["change_note"]


def test_overloaded_model_falls_back_and_records_the_real_model(flow, propose):
    good = submission(flow)
    m, fake = propose([[("inspect_source_schema", {})], *BUSY, [("submit_plan", good)]])
    main, backup = fake.models_used[0], fake.models_used[-1]
    assert main != backup and fake.models_used == [main] * (1 + len(BUSY)) + [backup]
    assert len(fake.requests[-1]) == 1
    assert m["plan"]["model"] == backup and "fallback" in m["plan"]["change_note"]


def test_timeout_moves_straight_to_the_fallback_model(flow, propose):
    m, fake = propose([httpx2.ReadTimeout("The read operation timed out"), [("submit_plan", submission(flow))]])
    assert fake.models_used == ["main-model", "backup-model"] and m["plan"]["model"] == "backup-model"


def test_error_when_every_model_is_overloaded(propose, sql):
    with pytest.raises(AppError, match="unavailable right now"):
        propose([*BUSY, *BUSY])
    assert not sql("SELECT 1 FROM plan_versions")


def test_agent_gives_up_after_the_turn_limit(propose):
    with pytest.raises(AppError, match="did not submit"):
        propose([[("list_transformations", {})]] * gemini.MAX_TURNS)


def test_gemini_without_key_is_a_clear_error(flow):
    m = flow.post("", 201, name="x", actor=ACTOR)
    r = flow.post(f"/{m['id']}/propose", 409, actor=ACTOR, planner="gemini")
    assert r["code"] == "gemini_not_configured"


def test_answers_reach_the_agent(flow, sql):
    good = submission(flow)
    m = flow.planned()
    q = m["plan"]["content"]["clarification_questions"][0]["question"]
    flow.post(f"/{m['id']}/answers", question=q, answer="Use premium", actor=ACTOR)
    fake, conn = FakeGemini([[("submit_plan", good)]]), db.connect()
    service.propose(conn, m["id"], "gemini", ACTOR, client=fake)
    conn.close()
    assert "Use premium" in fake.requests[0][0].parts[0].text


def test_edit_during_planning_wins(flow, client):
    good = submission(flow)
    m = flow.planned()
    fake, conn = FakeGemini([[("submit_plan", good)]]), db.connect()
    original = fake.models.generate_content

    def edit_meanwhile(**kw):
        flow.edit(m, lambda ms: ms.pop())
        return original(**kw)
    fake.models.generate_content = edit_meanwhile
    with pytest.raises(AppError) as e:
        service.propose(conn, m["id"], "gemini", ACTOR, client=fake)
    assert e.value.code == "stale_version"
    assert plans.current_version(conn, m["id"])["origin"] == "user"
    conn.close()
