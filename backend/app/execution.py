import json
import sqlite3

from . import config, datasets, engine, plans
from .catalog import TARGET_FIELDS
from .db import audit, now, transaction
from .errors import conflict

EXECUTABLE = {"approved", "partial", "completed"}
TARGET_COLUMNS = list(TARGET_FIELDS)


class SimulatedFailure(Exception):
    pass


def source_rows(conn, migration_id: int) -> list[dict]:
    return datasets.for_migration(conn, migration_id).rows


def unowned_target_rows(conn, migration_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT * FROM target_customers t WHERE NOT EXISTS (SELECT 1 FROM migration_ledger l
           WHERE l.target_row_id = t.row_id AND l.migration_id = ?) ORDER BY row_id""", (migration_id,))]


def target_checksum(conn) -> str:
    return engine.canonical_hash([dict(r) for r in conn.execute("SELECT * FROM target_customers ORDER BY row_id")])


def row_hash(row: dict) -> str:
    return engine.canonical_hash({c: row[c] for c in TARGET_COLUMNS})


def dry_run(conn, migration_id: int, version: int, actor: str) -> int:
    with transaction(conn):
        migration = plans.get_migration(conn, migration_id)
        plan_row, plan = plans.require_approved(conn, migration_id, version)
        if migration["status"] != "approved":
            raise conflict("invalid_state", f"A dry run is only available before execution; "
                           f"this migration is '{migration['status']}'.")
        before = target_checksum(conn)
        results = engine.transform_and_validate(source_rows(conn, migration_id), plan, unowned_target_rows(conn, migration_id))
        after = target_checksum(conn)
        summary = {**engine.summarize(results), "plan_version": version,
                   "target_checksum_before": before, "target_checksum_after": after,
                   "target_unchanged": before == after}
        run_id = conn.execute(
            "INSERT INTO dry_runs (migration_id, plan_version_id, summary_json, records_json, created_at) VALUES (?,?,?,?,?)",
            (migration_id, plan_row["id"], json.dumps(summary), json.dumps([r.as_dict() for r in results]), now())
        ).lastrowid
        audit(conn, migration_id, "dry_run_completed", actor,
              {k: summary[k] for k in ("plan_version", "accepted", "rejected", "duplicates")})
    return run_id


def _claim(conn, migration_id: int, version: int, actor: str):
    with transaction(conn):
        migration = plans.get_migration(conn, migration_id)
        if migration["status"] == "running":
            raise conflict("already_running", "This migration is already running.")
        if migration["status"] == "rolled_back":
            raise conflict("rolled_back", "This migration was rolled back and is closed. Create a new migration.")
        plan_row, plan = plans.require_approved(conn, migration_id, version)
        if migration["status"] not in EXECUTABLE:
            raise conflict("invalid_state", f"Cannot execute while the migration is '{migration['status']}'.")
        attempt = conn.execute("SELECT COUNT(*) FROM execution_runs WHERE migration_id = ?",
                               (migration_id,)).fetchone()[0] + 1
        baseline = unowned_target_rows(conn, migration_id)
        run_id = conn.execute(
            """INSERT INTO execution_runs (migration_id, plan_version_id, attempt, status, triggered_by, started_at,
               baseline_json, baseline_checksum) VALUES (?,?,?,'running',?,?,?,?)""",
            (migration_id, plan_row["id"], attempt, actor, now(), json.dumps(baseline),
             engine.canonical_hash(baseline))).lastrowid
        plans.set_status(conn, migration_id, "running")
        audit(conn, migration_id, "execution_started" if attempt == 1 else "retry_started", actor,
              {"attempt": attempt, "plan_version": version, "plan_hash": plan_row["content_hash"]})
    return run_id, plan, baseline


def _quarantine(conn, migration_id, run_id, result) -> None:
    conn.execute(
        """INSERT INTO quarantine (migration_id, source_record_id, run_id, is_duplicate, source_json, errors_json,
           quarantined_at) VALUES (?,?,?,?,?,?,?)
           ON CONFLICT (migration_id, source_record_id) DO UPDATE SET run_id = excluded.run_id,
           is_duplicate = excluded.is_duplicate, errors_json = excluded.errors_json,
           quarantined_at = excluded.quarantined_at""",
        (migration_id, result.source_record_id, run_id, int(result.is_duplicate),
         json.dumps(result.source), json.dumps(result.errors), now()))


def _write_record(conn, migration_id, run_id, result) -> str:
    if result.accepted:
        try:
            row_id = conn.execute(
                f"INSERT INTO target_customers ({','.join(TARGET_COLUMNS)}) VALUES ({','.join('?' * len(TARGET_COLUMNS))})",
                [result.target[c] for c in TARGET_COLUMNS]).lastrowid
        except sqlite3.IntegrityError as exc:
            unique = "UNIQUE" in str(exc)
            result.errors.append({
                "target_field": str(exc).rsplit(".", 1)[-1] if unique else "(row)", "source_field": None,
                "code": "duplicate_in_target" if unique else "constraint_violation",
                "message": f"The target database refused the row: {exc}",
                "source_value": None, "transformed_value": None, "failed_step": None})
        else:
            conn.execute(
                """INSERT INTO migration_ledger (migration_id, source_record_id, run_id, target_row_id, record_hash,
                   inserted_at) VALUES (?,?,?,?,?,?)""",
                (migration_id, result.source_record_id, run_id, row_id, result.record_hash, now()))
            conn.execute("DELETE FROM quarantine WHERE migration_id = ? AND source_record_id = ?",
                         (migration_id, result.source_record_id))
            return "inserted"
    _quarantine(conn, migration_id, run_id, result)
    return "quarantined"


def execute(conn, migration_id: int, version: int, actor: str, fail_after: int | None = None) -> int:
    run_id, plan, baseline = _claim(conn, migration_id, version, actor)
    counts = {"inserted": 0, "quarantined": 0, "skipped": 0}
    try:
        results = engine.transform_and_validate(source_rows(conn, migration_id), plan, baseline)
        done = {r[0] for r in conn.execute(
            "SELECT source_record_id FROM migration_ledger WHERE migration_id = ?", (migration_id,))}
        batches = [results[i:i + config.BATCH_SIZE] for i in range(0, len(results), config.BATCH_SIZE)]
        for index, batch in enumerate(batches):
            if fail_after is not None and index >= fail_after:
                raise SimulatedFailure(f"Simulated interruption after {index} committed batches")
            with transaction(conn):
                tally = dict(counts)
                for result in batch:
                    if result.source_record_id in done:
                        tally["skipped"] += 1
                    else:
                        tally[_write_record(conn, migration_id, run_id, result)] += 1
                conn.execute(
                    """UPDATE execution_runs SET total = total + ?, inserted = ?, quarantined = ?, skipped = ?,
                       batches_committed = ? WHERE id = ?""",
                    (len(batch), tally["inserted"], tally["quarantined"], tally["skipped"], index + 1, run_id))
            counts = tally
        with transaction(conn):
            _finish(conn, migration_id, run_id, "completed", "completed", None)
            audit(conn, migration_id, "execution_completed", actor, counts)
    except Exception as exc:
        with transaction(conn):
            _finish(conn, migration_id, run_id, "failed", "partial", f"{type(exc).__name__}: {exc}")
            audit(conn, migration_id, "execution_failed", actor, {**counts, "error": str(exc)})
        if not isinstance(exc, SimulatedFailure):
            raise
    return run_id


def _finish(conn, migration_id, run_id, run_status, migration_status, error) -> None:
    conn.execute("UPDATE execution_runs SET status = ?, error = ?, finished_at = ? WHERE id = ?",
                 (run_status, error, now(), run_id))
    plans.set_status(conn, migration_id, migration_status)


def recover_interrupted(conn) -> int:
    with transaction(conn):
        rows = conn.execute("SELECT id, migration_id FROM execution_runs WHERE status = 'running'").fetchall()
        for r in rows:
            _finish(conn, r["migration_id"], r["id"], "interrupted", "partial",
                    "The server stopped during this attempt. Committed batches were kept.")
            audit(conn, r["migration_id"], "execution_interrupted", "system", {"run_id": r["id"]})
    return len(rows)


def reconcile(conn, migration_id: int, actor: str) -> int:
    with transaction(conn):
        migration = plans.get_migration(conn, migration_id)
        if migration["status"] not in ("completed", "partial"):
            raise conflict("invalid_state", f"Nothing to reconcile while the migration is '{migration['status']}'.")
        run = conn.execute("SELECT * FROM execution_runs WHERE migration_id = ? ORDER BY attempt DESC LIMIT 1",
                           (migration_id,)).fetchone()
        content = conn.execute("SELECT content_json FROM plan_versions WHERE id = ?",
                               (run["plan_version_id"],)).fetchone()[0]
        plan = plans.PlanContent(**json.loads(content))
        expected = engine.transform_and_validate(source_rows(conn, migration_id), plan, json.loads(run["baseline_json"]))
        summary = engine.summarize(expected)
        ledger = {r["source_record_id"]: dict(r) for r in conn.execute(
            "SELECT * FROM migration_ledger WHERE migration_id = ?", (migration_id,))}
        target = {r["row_id"]: dict(r) for r in conn.execute("SELECT * FROM target_customers")}
        quarantined = {r["source_record_id"]: r["is_duplicate"] for r in conn.execute(
            "SELECT source_record_id, is_duplicate FROM quarantine WHERE migration_id = ?", (migration_id,))}

        missing, mismatched, unexpected, present, matched = [], [], [], 0, 0
        for r in expected:
            entry = ledger.get(r.source_record_id)
            actual = target.get(entry["target_row_id"]) if entry else None
            if actual:
                present += 1
            if r.accepted and actual is None:
                why = ("It was inserted, but the target row no longer exists." if entry else
                       "It was quarantined during execution." if r.source_record_id in quarantined else
                       "It was never processed. The execution stopped before reaching it.")
                missing.append({"source_record_id": r.source_record_id, "customer_id": r.target["customer_id"],
                                "reason": why})
            elif actual and not r.accepted:
                unexpected.append({"source_record_id": r.source_record_id, "customer_id": actual["customer_id"],
                                   "reason": "This record should have been rejected but is in the target."})
            elif actual:
                fields = [{"field": c, "expected": r.target[c], "actual": actual[c]}
                          for c in TARGET_COLUMNS if r.target[c] != actual[c]]
                if fields:
                    mismatched.append({"source_record_id": r.source_record_id, "customer_id": r.target["customer_id"],
                                       "expected_hash": r.record_hash, "actual_hash": row_hash(actual),
                                       "fields": fields})
                else:
                    matched += 1
        duplicates = sum(quarantined.values())

        def check(name, want, got, problem):
            return {"name": name, "expected": want, "actual": got, "passed": want == got,
                    "explanation": "" if want == got else problem}

        n_src = summary["source_count"]
        checks = [
            check("Every source record is accounted for", n_src, len(ledger) + len(quarantined),
                  f"Source records neither inserted nor quarantined: {n_src - len(ledger) - len(quarantined)}. "
                  "Retry the execution to process them."),
            check("Accepted records are in the target", summary["accepted"], present,
                  f"Accepted records missing from the target: {len(missing)}. Unexpected records present: {len(unexpected)}."),
            check("Rejected records are quarantined", summary["rejected"], len(quarantined),
                  "The number of quarantined records differs from the number the plan rejects."),
            check("Duplicates match", summary["duplicates"], duplicates,
                  "The number of quarantined duplicates differs from the number the plan detects."),
            check("Record contents match", 0, len(mismatched),
                  f"Target rows changed after insertion: {len(mismatched)}. "
                  "They no longer hold the values the approved plan produces."),
        ]
        status = "matched" if all(c["passed"] for c in checks) and not missing and not unexpected else "mismatched"
        report = {"source_count": n_src, "accepted": summary["accepted"], "rejected": summary["rejected"],
                  "inserted": present, "quarantined": len(quarantined), "duplicates": duplicates,
                  "matched_records": matched, "checks": checks, "missing": missing, "mismatched": mismatched,
                  "unexpected": unexpected, "attempt": run["attempt"]}
        report_id = conn.execute(
            "INSERT INTO reconciliation_reports (migration_id, run_id, status, report_json, created_at) VALUES (?,?,?,?,?)",
            (migration_id, run["id"], status, json.dumps(report), now())).lastrowid
        audit(conn, migration_id, "reconciled", actor,
              {"status": status, "missing": len(missing), "mismatched": len(mismatched)})
    return report_id


def rollback(conn, migration_id: int, actor: str, reason: str) -> None:
    with transaction(conn):
        migration = plans.get_migration(conn, migration_id)
        if migration["status"] not in ("completed", "partial"):
            raise conflict("invalid_state", f"Cannot roll back a migration that is '{migration['status']}'.")
        before = engine.canonical_hash(unowned_target_rows(conn, migration_id))
        owned = conn.execute("SELECT COUNT(*) FROM migration_ledger WHERE migration_id = ?",
                             (migration_id,)).fetchone()[0]
        deleted = conn.execute(
            "DELETE FROM target_customers WHERE row_id IN (SELECT target_row_id FROM migration_ledger WHERE migration_id = ?)",
            (migration_id,)).rowcount
        after = target_checksum(conn)
        if after != before:
            raise RuntimeError("Rollback would change rows outside this migration; nothing was changed.")
        original = conn.execute("SELECT baseline_checksum FROM execution_runs WHERE migration_id = ? AND attempt = 1",
                                (migration_id,)).fetchone()[0]
        ts = now()
        conn.execute("UPDATE migration_ledger SET rolled_back_at = ? WHERE migration_id = ?", (ts, migration_id))
        conn.execute(
            """INSERT INTO rollbacks (migration_id, rows_deleted, rows_already_absent, checksum_before, checksum_after,
               original_checksum, reason, performed_by, performed_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (migration_id, deleted, owned - deleted, before, after, original, reason, actor, ts))
        plans.set_status(conn, migration_id, "rolled_back")
        audit(conn, migration_id, "rolled_back", actor,
              {"rows_deleted": deleted, "rows_already_absent": owned - deleted, "reason": reason,
               "matches_original_state": after == original})
