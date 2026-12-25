import threading

from .conftest import ACTOR

TARGET = "SELECT * FROM target_customers ORDER BY row_id"
SOURCE, EXISTING = 300, 12


def dump(sql):
    return [tuple(r) for r in sql(TARGET)]


def test_valid_records_are_migrated(flow, sql):
    m = flow.approved()
    run = flow.execute(m)
    assert run["status"] == "completed"
    assert run["inserted"] + run["quarantined"] == SOURCE
    assert len(dump(sql)) == EXISTING + run["inserted"]
    src = sql("SELECT * FROM source_customers WHERE seq = 5")[0]
    assert src["full_name"].startswith("  ")
    row = sql("SELECT * FROM target_customers WHERE customer_id = 10005")[0]
    assert row["email"] == src["email_addr"].strip().lower()
    assert f"{row['first_name']} {row['last_name']}" == src["full_name"].strip()
    mm, dd, yyyy = src["signup_dt"].split("/")
    assert row["signup_date"] == f"{yyyy}-{mm}-{dd}"


def test_defects_are_quarantined_with_evidence(flow, sql):
    m = flow.approved()
    run = flow.execute(m)
    q = {r["source_record_id"]: r for r in flow.get(f"/{m['id']}/quarantine")}
    assert len(q) == run["quarantined"] == 26

    def err(idx):
        [e] = q[f"SRC-{idx + 1:04d}"]["errors"]
        return e["target_field"], e["code"], e["source_value"]
    assert err(11) == ("email", "missing_required", "")
    assert err(88) == ("last_name", "missing_required", "Madonna")
    assert err(22) == ("age", "invalid_type", "forty")
    assert err(149) == ("loyalty_points", "invalid_type", "1,250")
    assert err(120) == ("signup_date", "invalid_type", "02/30/2020")
    assert err(77) == ("status", "constraint_violation", "Suspended")
    dups = {k for k, r in q.items() if r["is_duplicate"]}
    assert dups == {f"SRC-{i + 1:04d}" for i in (140, 175, 270, 285, 210, 50, 100, 150)}
    assert not sql("SELECT 1 FROM target_customers WHERE email = '' OR last_name = ''")


def test_unsupported_transformation_is_rejected(flow):
    m = flow.planned()

    def inject(mappings):
        mappings[0]["transformations"] = [{"type": "python_eval", "code": "1"}]
    r = flow.edit(m, inject, status=422)
    assert r["code"] == "unsupported_transformation"
    assert len(flow.get(f"/{m['id']}/versions")) == 1


def test_execution_requires_approval_of_the_exact_version(flow, sql):
    before = dump(sql)
    m = flow.planned()
    assert flow.execute(m, 409)["code"] == "not_approved"
    m = flow.decide(m)

    def drop_phone(mappings):
        mappings[:] = [x for x in mappings if x["target_field"] != "phone"]
    v2 = flow.edit(m, drop_phone)
    assert v2["plan"]["version"] == 2 and v2["status"] == "pending_approval"
    assert flow.execute(m, 409)["code"] == "stale_version"
    assert flow.execute(v2, 409)["code"] == "not_approved"
    assert flow.decide(m, status=409)["code"] == "stale_version"
    v2 = flow.decide(v2, "rejected")
    assert flow.execute(v2, 409)["code"] == "not_approved"
    assert dump(sql) == before
    assert not sql("SELECT 1 FROM execution_runs")


def test_plan_with_missing_required_mapping_cannot_be_approved(flow):
    def drop_email(mappings):
        mappings[:] = [x for x in mappings if x["target_field"] != "email"]
    m = flow.edit(flow.planned(), drop_email)
    r = flow.decide(m, status=422)
    assert r["code"] == "plan_invalid" and r["details"][0]["target_field"] == "email"


def test_tampered_plan_content_fails_the_hash_check(flow, sql):
    m = flow.approved()
    sql("DROP TRIGGER plan_versions_immutable")
    sql("UPDATE plan_versions SET content_json = replace(content_json, 'standard', 'premium')")
    assert flow.execute(m, 409)["code"] == "hash_mismatch"


def test_dry_run_never_writes_to_the_target(flow, sql):
    m = flow.planned()
    body = {"actor": ACTOR, "version": 1}
    assert flow.post(f"/{m['id']}/dry-run", 409, **body)["code"] == "not_approved"
    flow.decide(m)
    before = dump(sql)
    d = flow.post(f"/{m['id']}/dry-run", **body)
    assert dump(sql) == before and d["summary"]["target_unchanged"]
    assert not sql("SELECT 1 FROM migration_ledger") and not sql("SELECT 1 FROM quarantine")
    run = flow.execute(m)
    assert (d["summary"]["accepted"], d["summary"]["rejected"]) == (run["inserted"], run["quarantined"])


def test_retry_after_completion_inserts_nothing(flow, sql):
    m = flow.approved()
    first = flow.execute(m)
    before = dump(sql)
    again = flow.execute(m)
    assert again["attempt"] == 2 and again["status"] == "completed"
    assert again["inserted"] == 0 and again["skipped"] == first["inserted"]
    assert dump(sql) == before
    assert sql("SELECT COUNT(*) FROM quarantine")[0][0] == 26


def test_simultaneous_execute_requests_insert_once(flow, client, sql):
    m = flow.approved()
    codes = []
    body = {"actor": ACTOR, "version": 1}
    threads = [threading.Thread(target=lambda: codes.append(
        client.post(f"/api/migrations/{m['id']}/execute", json=body).status_code)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 200 in codes and set(codes) <= {200, 409}
    assert len(dump(sql)) == EXISTING + SOURCE - 26


def test_partial_execution_recovers_to_the_same_result(flow, sql):
    m = flow.approved()
    partial = flow.execute(m, simulate_failure_after_batches=2)
    assert partial["status"] == "failed" and partial["batches_committed"] == 2 and partial["total"] == 100
    assert len(dump(sql)) == EXISTING + partial["inserted"]
    assert flow.get(f"/{m['id']}")["status"] == "partial"
    rec = flow.reconcile(m)
    assert rec["status"] == "mismatched"
    assert "never processed" in rec["report"]["missing"][0]["reason"]
    retry = flow.execute(m)
    assert retry["status"] == "completed" and retry["skipped"] == partial["inserted"]
    assert retry["inserted"] + partial["inserted"] == SOURCE - 26
    assert flow.reconcile(m)["status"] == "matched"


def test_process_crash_is_recovered_at_startup(flow, client, sql):
    m = flow.approved()
    flow.execute(m, simulate_failure_after_batches=1)
    sql("UPDATE execution_runs SET status = 'running'")
    sql("UPDATE migrations SET status = 'running'")
    from app import db, execution
    conn = db.connect()
    assert execution.recover_interrupted(conn) == 1
    conn.close()
    assert flow.get(f"/{m['id']}/runs")[0]["status"] == "interrupted"
    assert flow.execute(m)["status"] == "completed"
    assert flow.reconcile(m)["status"] == "matched"


def test_reconciliation_detects_changed_and_deleted_rows(flow, sql):
    m = flow.approved()
    flow.execute(m)
    r = flow.reconcile(m)["report"]
    assert r["source_count"] == r["inserted"] + r["quarantined"] == SOURCE and r["duplicates"] == 8
    sql("UPDATE target_customers SET first_name = 'Tampered' WHERE customer_id = 10001")
    sql("DELETE FROM target_customers WHERE customer_id = 10002")
    bad = flow.reconcile(m)
    assert bad["status"] == "mismatched"
    [mm] = bad["report"]["mismatched"]
    assert mm["customer_id"] == 10001 and mm["expected_hash"] != mm["actual_hash"]
    assert [(f["field"], f["actual"]) for f in mm["fields"]] == [("first_name", "Tampered")]
    [missing] = bad["report"]["missing"]
    assert missing["customer_id"] == 10002 and "no longer exists" in missing["reason"]
    assert all(c["explanation"] for c in bad["report"]["checks"] if not c["passed"])


def test_rollback_restores_the_original_target(flow, sql):
    original = dump(sql)
    m = flow.approved()
    flow.execute(m)
    after = flow.rollback(m)
    assert after["status"] == "rolled_back" and dump(sql) == original
    [rb] = flow.c.get("/api/history", params={"migration_id": m["id"]}).json()["rollbacks"]
    assert rb["rows_deleted"] == SOURCE - 26 and rb["checksum_after"] == rb["original_checksum"]
    assert flow.execute(m, 409)["code"] == "rolled_back"
    assert flow.rollback(m, 409)["code"] == "invalid_state"
    m2 = flow.approved("Second try")
    assert flow.execute(m2)["inserted"] == SOURCE - 26


def test_rollback_only_touches_the_selected_migration(flow, sql):
    a, b = flow.approved("A"), flow.approved("B")
    flow.execute(a, simulate_failure_after_batches=2)
    kept = flow.execute(b)
    assert kept["inserted"] > 0
    b_rows = {r[0] for r in sql("SELECT target_row_id FROM migration_ledger WHERE migration_id = ?", b["id"])}
    flow.rollback(a)
    left = {r["row_id"] for r in sql(TARGET)}
    assert b_rows <= left and len(left) == EXISTING + kept["inserted"]
    assert flow.reconcile(b)["status"] == "matched"
    assert flow.execute(b)["inserted"] > 0
    assert flow.reconcile(b)["status"] == "matched"


def test_source_is_capped_at_1000_records(client, sql):
    import pytest
    import sqlite3
    from app import db, seed
    from app.errors import AppError
    conn = db.connect()
    with pytest.raises(AppError):
        seed.load_source(conn, [{}] * 1001)
    for i in range(301, 1001):
        conn.execute("INSERT INTO source_customers (source_record_id, seq) VALUES (?,?)", (f"X{i}", i))
    with pytest.raises(sqlite3.IntegrityError, match="limited to 1000"):
        conn.execute("INSERT INTO source_customers (source_record_id, seq) VALUES ('X', 1001)")
    conn.close()


def test_history_records_every_step(flow):
    m = flow.approved()
    flow.execute(m, simulate_failure_after_batches=1)
    flow.execute(m)
    flow.reconcile(m)
    flow.rollback(m)
    h = flow.c.get("/api/history", params={"migration_id": m["id"]}).json()
    assert [e["event_type"] for e in reversed(h["events"])] == [
        "migration_created", "plan_version_created", "plan_approved", "execution_started", "execution_failed",
        "retry_started", "execution_completed", "reconciled", "rolled_back"]
    assert [r["attempt"] for r in h["runs"]] == [2, 1] and len(h["approvals"]) == 1
