import re
import socket
import sqlite3
from pathlib import Path

import pytest

from app import config, db, plans, samples, seed
from app.agent import model, rules, service, training
from app.agent.tools import TOOLS, Toolbox
from app.datasets import Source
from app.errors import AppError

from .conftest import ACTOR
from .test_datasets import CSV, upload
from .test_samples import COUNTS, use


def test_saved_model_is_accurate_on_names_it_never_saw():
    known, unseen = training.split_names()
    assert not {n for ns in known.values() for n in ns} & {n for ns in unseen.values() for n in ns}
    score, total = training.accuracy(model.load(), seed=123)
    assert total > 800 and score > 0.9


def test_training_script_learns(tmp_path, monkeypatch):
    monkeypatch.setattr(training, "MODEL_FILE", tmp_path / "model.json")
    training.main()
    assert (tmp_path / "model.json").read_bytes() == model.MODEL_FILE.read_bytes().replace(b"\r\n", b"\n")


def test_model_finds_the_same_columns_as_the_name_list_in_every_sample():
    tables = {name: rows for name, (_, rows) in samples.generate().items()}
    tables["legacy"] = seed.read_csv(config.SOURCE_CSV)
    targets = ["customer_id", "first_name", "last_name", "email", "phone", "age", "signup_date", "country_code",
               "postal_code", "status", "loyalty_points", "customer_segment"]
    for name, rows in tables.items():
        columns = {c: [r[c] for r in rows[::max(1, len(rows) // 20)][:20]] for c in rows[0] if c != "source_record_id"}
        by_model, by_name = model.choose(columns, targets), rules.match_by_name(columns, targets)
        assert {t: m.source for t, m in by_model.items()} == {t: m.source for t, m in by_name.items()}, name


def test_model_uses_values_and_leaves_look_alikes_alone():
    dates = [f"2021-03-{d:02d}" for d in range(1, 21)]
    emails = [f"a{i}@example.com" for i in range(20)]
    found = model.assign({"Date of Birth": dates, "Member Since": dates, "Column7": emails, "Branch": ["Harbour"] * 20, "Empty": [""] * 20})
    assert {k: v[0] for k, v in found.items()} == {"signup_date": "Member Since", "email": "Column7"}


@pytest.mark.parametrize("name,total,accepted,duplicates", COUNTS)
def test_trained_model_migrates_each_sample(client, flow, name, total, accepted, duplicates):
    use(client, name)
    m = flow.approved(planner="local")
    assert (m["plan"]["origin"], m["plan"]["model"]) == ("local", "column-matcher-1")
    assert flow.execute(m)["inserted"] == accepted
    assert flow.reconcile(m)["status"] == "matched"


def test_trained_model_reads_columns_the_name_list_does_not_know(client, flow):
    renamed = CSV.replace("Customer ID", "Patron Ref").replace("Surname", "Second Name").replace("Join Date", "Enrolled").replace("Pin Code", "Mailing Zip")
    upload(client, renamed)
    flow.decide(flow.planned(), status=422)
    m = flow.approved(planner="local")
    assert flow.execute(m)["inserted"] == 2


def test_planning_works_without_any_network(flow, monkeypatch):
    def refuse(*_):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert flow.planned(planner="local")["plan"]["origin"] == "local"


def test_project_has_no_api_clients_keys_or_passwords():
    root = config.BACKEND_DIR.parent
    files = [p for folder in ("backend/app", "frontend/src") for p in (root / folder).rglob("*") if p.suffix in (".py", ".ts", ".tsx")]
    files += [root / "backend/requirements.txt", root / "render.yaml", root / "Dockerfile"]
    banned = re.compile(r"api[_-]?key|password|secret|openai|gemini|genai|sk-[a-z0-9]{8}|https?://(?!localhost|127\.0\.0\.1)", re.I)
    assert not [(p.name, banned.search(p.read_text("utf-8")).group()) for p in files if banned.search(p.read_text("utf-8"))]
    assert not list(Path(config.BACKEND_DIR).glob(".env*"))


def test_unknown_planner_is_refused(flow):
    m = flow.post("", 201, name="x", actor=ACTOR)
    for name in ("openai", "gemini", "other"):
        flow.post(f"/{m['id']}/propose", 422, actor=ACTOR, planner=name)


def test_edit_during_planning_wins(flow, monkeypatch):
    m = flow.planned()
    original = model.choose

    def edit_meanwhile(*args):
        flow.edit(m, lambda ms: ms.pop())
        return original(*args)
    monkeypatch.setattr(model, "choose", edit_meanwhile)
    conn = db.connect()
    with pytest.raises(AppError) as e:
        service.propose(conn, m["id"], "local", ACTOR)
    assert e.value.code == "stale_version"
    assert plans.current_version(conn, m["id"])["origin"] == "user"
    conn.close()


def test_planner_failure_is_recorded(flow, sql, monkeypatch):
    def broken(*_):
        raise ValueError("bad model file")
    monkeypatch.setattr(model, "choose", broken)
    m = flow.post("", 201, name="x", actor=ACTOR)
    assert "bad model file" in flow.post(f"/{m['id']}/propose", 500, actor=ACTOR, planner="local")["message"]
    assert not sql("SELECT 1 FROM plan_versions")
    assert sql("SELECT status FROM agent_runs")[0][0] == "failed"


def test_tools_are_a_closed_set():
    box = Toolbox(Source({"fields": []}, []))
    assert all(hasattr(Toolbox, f"_{name}") for name in TOOLS)
    assert "does not exist" in box.call("run_sql", {"q": "DROP TABLE x"})["error"]
    assert "Invalid arguments" in box.call("sample_source_records", {"limit": "many"})["error"]
    bad = [{"target_field": "email", "transformations": [{"type": "run_python"}]}]
    assert "error" in box.call("submit_plan", {"summary": "x", "mappings": bad}) and box.plan is None


def test_rule_based_plan_is_labelled_and_complete(flow):
    p = flow.planned()["plan"]
    assert p["origin"] == "rules" and p["model"] is None
    assert not [i for i in p["issues"] if i["level"] == "error"]
    assert p["content"]["risks"] and p["content"]["clarification_questions"]


@pytest.mark.parametrize("old_origins", ["'gemini','rules','user'", "'openai','gemini','rules','user'"])
def test_database_with_older_plans_is_upgraded_without_losing_them(client, flow, tmp_path, old_origins):
    m = flow.approved()
    raw = sqlite3.connect(tmp_path / "test.db")
    sql = raw.execute("SELECT sql FROM sqlite_master WHERE name = 'plan_versions'").fetchone()[0]
    raw.executescript("PRAGMA foreign_keys=OFF; CREATE TABLE keep AS SELECT * FROM plan_versions; UPDATE keep SET origin = 'gemini', model = 'old';"
                      "DROP TABLE plan_versions;" + sql.replace("'local','rules','user'", old_origins)
                      + "; INSERT INTO plan_versions SELECT * FROM keep; DROP TABLE keep;")
    raw.close()
    conn = db.connect()
    db.init_schema(conn)
    db.init_schema(conn)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE plan_versions SET model = 'x'")
    conn.close()
    assert flow.get(f"/{m['id']}")["plan"] == {**m["plan"], "origin": "gemini", "model": "old"}
    assert flow.planned(planner="local")["plan"]["origin"] == "local"
    assert flow.execute(m)["inserted"] == 274
