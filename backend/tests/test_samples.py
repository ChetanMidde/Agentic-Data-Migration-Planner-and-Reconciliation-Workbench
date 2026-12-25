import pytest

from app import config, datasets, db, samples, seed

from .conftest import ACTOR


def use(client, name):
    dataset_id = next(s["id"] for s in client.get("/api/sources").json() if s["name"] == name)
    assert client.post("/api/sources/select", json={"dataset_id": dataset_id, "actor": ACTOR}).status_code == 200


COUNTS = [("online_store_customers.csv", 120, 114, 1), ("bank_customers.csv", 150, 142, 2), ("gym_members.csv", 80, 76, 1),
          ("hotel_guests.csv", 100, 95, 1), ("telecom_subscribers.csv", 200, 191, 2)]


@pytest.mark.parametrize("name,total,accepted,duplicates", COUNTS)
def test_sample_runs_the_whole_workflow(client, flow, sql, name, total, accepted, duplicates):
    use(client, name)
    m = flow.approved()
    dry = flow.post(f"/{m['id']}/dry-run", actor=ACTOR, version=1)["summary"]
    assert (dry["source_count"], dry["accepted"], dry["duplicates"]) == (total, accepted, duplicates)
    assert flow.execute(m, simulate_failure_after_batches=1)["status"] == "failed"
    assert 0 < sql("SELECT COUNT(*) FROM target_customers")[0][0] - 12 < accepted
    flow.execute(m)
    assert sql("SELECT COUNT(*) FROM target_customers")[0][0] == 12 + accepted
    assert len(flow.get(f"/{m['id']}/quarantine")) == total - accepted
    assert flow.reconcile(m)["status"] == "matched"
    flow.rollback(m)
    assert sql("SELECT COUNT(*) FROM target_customers")[0][0] == 12


def test_all_samples_fit_in_one_target(client, flow, sql):
    flow.execute(flow.approved("legacy"))
    for name, *_ in COUNTS:
        use(client, name)
        flow.execute(flow.approved(name))
    assert sql("SELECT COUNT(*) FROM target_customers")[0][0] == 12 + 274 + sum(c[2] for c in COUNTS)


def test_files_match_the_generator():
    for name, (separator, rows) in samples.generate().items():
        columns, records = datasets.parse_csv((config.SAMPLES_DIR / name).read_bytes())
        assert [list(v.values()) for _, v in records] == [[r[c] for c in columns] for r in rows]


def test_older_database_gains_the_samples_once_and_keeps_its_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_DB_PATH", str(tmp_path / "old.db"))
    conn = db.connect()
    conn.execute("""CREATE TABLE datasets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, columns_json TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    conn.execute("INSERT INTO datasets VALUES (1, 'gym_members.csv', '[\"a\"]', 1, 'x', 'x')")
    seed.ensure_seeded(conn)
    seed.ensure_seeded(conn)
    assert datasets.active_id(conn) == 1
    assert [r[0] for r in conn.execute("SELECT sample_key FROM datasets ORDER BY id")] == [None, *samples.SAMPLES]
    seed.reset(conn)
    assert datasets.active_id(conn) is None and len(datasets.listing(conn)) == 6
    conn.close()
