import sqlite3

import pytest
from fastapi.testclient import TestClient

ACTOR = "Test Reviewer"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("APP_PASSWORD", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "main-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "backup-model")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-test")
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sql(client, tmp_path):
    conn = sqlite3.connect(tmp_path / "test.db", isolation_level=None)
    conn.row_factory = sqlite3.Row
    yield lambda q, *a: conn.execute(q, a).fetchall()
    conn.close()


class Flow:
    def __init__(self, client):
        self.c = client

    def post(self, path, status=200, **body):
        r = self.c.post(f"/api/migrations{path}", json=body)
        assert r.status_code == status, r.text
        return r.json()

    def get(self, path):
        r = self.c.get(f"/api/migrations{path}")
        assert r.status_code == 200, r.text
        return r.json()

    def planned(self, name="Test"):
        m = self.post("", 201, name=name, actor=ACTOR)
        return self.post(f"/{m['id']}/propose", actor=ACTOR, planner="rules")

    def decide(self, m, decision="approved", status=200):
        return self.post(f"/{m['id']}/decision", status, version=m["plan"]["version"],
                         plan_hash=m["plan"]["content_hash"], decision=decision, reviewer=ACTOR)

    def approved(self, name="Test"):
        return self.decide(self.planned(name))

    def execute(self, m, status=200, **extra):
        return self.post(f"/{m['id']}/execute", status, actor=ACTOR, version=m["plan"]["version"], **extra)

    def edit(self, m, change, status=201):
        mappings = m["plan"]["content"]["mappings"]
        change(mappings)
        return self.post(f"/{m['id']}/versions", status, actor=ACTOR, base_version=m["plan"]["version"],
                         mappings=mappings)

    def reconcile(self, m):
        return self.post(f"/{m['id']}/reconcile", actor=ACTOR)

    def rollback(self, m, status=200):
        return self.post(f"/{m['id']}/rollback", status, actor=ACTOR, reason="testing")


@pytest.fixture
def flow(client):
    return Flow(client)
