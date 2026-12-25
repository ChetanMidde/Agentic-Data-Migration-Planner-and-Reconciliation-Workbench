import json

import httpx2
import pytest

from app import db, plans
from app.agent import openai, service
from app.agent.tools import DECLARATIONS, Toolbox
from app.datasets import Source
from app.errors import AppError

from .conftest import ACTOR


def submission(flow):
    content = flow.planned("template")["plan"]["content"]
    for m in content["mappings"]:
        for t in m["transformations"]:
            if t["type"] == "default_value":
                v = t.pop("value")
                t["integer_value" if isinstance(v, int) else "string_value"] = v
    return content


def calls(*items):
    return httpx2.Response(200, json={"output": [{"type": "reasoning", "id": "rs", "encrypted_content": "x"}, *(
        {"type": "function_call", "call_id": f"c{i}", "name": n, "arguments": a if isinstance(a, str) else json.dumps(a)}
        for i, (n, a) in enumerate(items))]})


def error(status, code):
    return httpx2.Response(status, json={"error": {"code": code, "type": code, "message": code}})


@pytest.fixture
def propose(flow, monkeypatch):
    monkeypatch.setattr(openai.time, "sleep", lambda _: None)

    def run(*responses):
        queue, sent = list(responses), []

        def handler(request):
            sent.append(json.loads(request.content))
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        m = flow.post("", 201, name="AI", actor=ACTOR)
        conn = db.connect()
        try:
            service.propose(conn, m["id"], "openai", ACTOR, client=httpx2.Client(transport=httpx2.MockTransport(handler)))
        finally:
            conn.close()
        return flow.get(f"/{m['id']}"), sent
    return run


def last_error(request):
    return json.loads(request["input"][-1]["output"])["error"]


def test_agent_cannot_use_unsupported_transformations_or_unknown_tools(flow, propose):
    good = submission(flow)
    bad = {**good, "mappings": [{**good["mappings"][0], "transformations": [{"type": "run_python"}]}]}
    m, sent = propose(calls(("run_sql", {"q": "DROP TABLE x"})), calls(("submit_plan", bad)), calls(("submit_plan", good)))
    [run] = flow.get(f"/{m['id']}/agent-runs")
    assert [(s["tool"], s["ok"]) for s in run["steps"]] == [("run_sql", False), ("submit_plan", False), ("submit_plan", True)]
    assert "does not exist" in last_error(sent[1])
    assert "run_python" not in str(m["plan"]["content"])


def test_agent_must_fix_incompatible_types(flow, propose):
    good = submission(flow)
    bad = {**good, "mappings": [{**good["mappings"][0], "transformations": [{"type": "direct_copy"}]}]}
    m, sent = propose(calls(("submit_plan", bad)), calls(("submit_plan", good)))
    assert "needs integer" in last_error(sent[1])
    assert m["plan"]["version"] == 1


def test_error_when_openai_stays_overloaded(propose, sql):
    with pytest.raises(AppError, match="503"):
        propose(*[error(503, "busy") for _ in range(1 + len(openai.RETRY_WAITS))])
    assert not sql("SELECT 1 FROM plan_versions")


@pytest.mark.parametrize("problem,message", [
    (httpx2.ReadTimeout("slow"), "did not respond"), (httpx2.ConnectError("down"), "could not be reached")])
def test_network_problems_are_explained(propose, problem, message):
    with pytest.raises(AppError, match=message):
        propose(problem)


def test_agent_gives_up_after_the_turn_limit(propose):
    with pytest.raises(AppError, match="did not submit"):
        propose(*[calls(("list_transformations", {})) for _ in range(openai.MAX_TURNS)])


def scripted(handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_answers_reach_the_agent(flow):
    good, sent = submission(flow), []
    m = flow.planned()
    q = m["plan"]["content"]["clarification_questions"][0]["question"]
    flow.post(f"/{m['id']}/answers", question=q, answer="Use premium", actor=ACTOR)

    def handler(request):
        sent.append(json.loads(request.content))
        return calls(("submit_plan", good))
    conn = db.connect()
    service.propose(conn, m["id"], "openai", ACTOR, client=scripted(handler))
    conn.close()
    assert "Use premium" in sent[0]["input"][0]["content"]


def test_edit_during_planning_wins(flow):
    good = submission(flow)
    m = flow.planned()

    def edit_meanwhile(_):
        flow.edit(m, lambda ms: ms.pop())
        return calls(("submit_plan", good))
    conn = db.connect()
    with pytest.raises(AppError) as e:
        service.propose(conn, m["id"], "openai", ACTOR, client=scripted(edit_meanwhile))
    assert e.value.code == "stale_version"
    assert plans.current_version(conn, m["id"])["origin"] == "user"
    conn.close()


def test_declared_tools_match_the_toolbox():
    assert all(hasattr(Toolbox, f"_{d['name']}") for d in DECLARATIONS)


def test_rule_based_plan_is_labelled_and_complete(flow):
    m = flow.planned()
    p = m["plan"]
    assert p["origin"] == "rules" and p["model"] is None
    assert not [i for i in p["issues"] if i["level"] == "error"]
    assert p["content"]["risks"] and p["content"]["clarification_questions"]


def test_malformed_tool_arguments_are_returned_to_the_agent():
    assert "Invalid arguments" in Toolbox(Source({"fields": []}, [])).call("sample_source_records", {"limit": "many"})["error"]
