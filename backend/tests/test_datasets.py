import sqlite3

import pytest

from app import datasets, db
from app.errors import AppError

from .conftest import ACTOR

CSV = """Customer ID,First Name,Surname,E-mail,Join Date,Country,Pin Code,Status
0901,Asha,Rao,ASHA@example.com,2021-03-04,in,01234,Active
0902,"Ben, Jr",Lee,ben@example.com,2021-13-04,US,99999,active
0903,Cy,Poe,asha@example.com,2022-01-02,US,99999,pending
0904,Di,Fox,di@example.com,2022-05-06,GB,,Inactive
"""


def upload(client, text, status=201, name="crm.csv"):
    r = client.post("/api/sources", params={"file_name": name, "actor": ACTOR},
                    content=text if isinstance(text, bytes) else text.encode(), headers={"Content-Type": "text/csv"})
    assert r.status_code == status, r.text
    return r.json()


def test_uploaded_file_is_planned_migrated_reconciled_and_rolled_back(client, flow, sql):
    upload(client, CSV)
    schema = client.get("/api/schemas").json()["source"]
    assert (schema["name"], schema["record_count"]) == ("crm.csv", 4)
    assert len(client.get("/api/profile").json()) == 8
    m = flow.approved()
    assert m["source_name"] == "crm.csv" and m["source_fields"][0]["name"] == "Customer ID"
    dry = flow.post(f"/{m['id']}/dry-run", actor=ACTOR, version=1)["summary"]
    assert (dry["accepted"], dry["rejected"], dry["duplicates"]) == (2, 2, 1)
    flow.execute(m)
    [row] = sql("SELECT * FROM target_customers WHERE customer_id = 901")
    assert (row["first_name"], row["last_name"], row["email"], row["signup_date"], row["country_code"],
            row["postal_code"], row["status"]) == ("Asha", "Rao", "asha@example.com", "2021-03-04", "IN", "01234", "active")
    assert [q["source_record_id"] for q in flow.get(f"/{m['id']}/quarantine")] == ["ROW-0002", "ROW-0003"]
    assert flow.reconcile(m)["status"] == "matched"
    flow.rollback(m)
    assert sql("SELECT COUNT(*) FROM target_customers")[0][0] == 12


def test_migration_keeps_its_dataset_after_another_upload(client, flow):
    sample = flow.approved("sample")
    flow.execute(sample, simulate_failure_after_batches=2)
    upload(client, CSV)
    assert flow.execute(sample)["total"] == 300
    assert flow.reconcile(sample)["status"] == "matched"
    assert flow.get(f"/{sample['id']}")["source_name"] == "legacy_customers"
    mapping = {"target_field": "email", "source_field": "E-mail", "transformations": [{"type": "direct_copy"}]}
    issues = flow.post(f"/{sample['id']}/validate", mappings=[mapping])["issues"]
    assert "unknown_source_field" in {i["code"] for i in issues}


def test_switching_back_to_the_sample(client, flow):
    upload(client, CSV)
    r = client.post("/api/sources/select", json={"dataset_id": None, "actor": ACTOR})
    assert [(s["name"], s["is_sample"]) for s in r.json() if s["is_active"]] == [("legacy_customers", True)]
    assert (r.json()[-1]["name"], r.json()[-1]["is_sample"]) == ("crm.csv", False)
    assert flow.planned()["source_name"] == "legacy_customers"
    assert client.post("/api/sources/select", json={"dataset_id": 99, "actor": ACTOR}).status_code == 404


def test_unrecognised_required_column_blocks_approval_until_mapped(client, flow):
    upload(client, CSV.replace("Customer ID", "Ref"))
    m = flow.planned()
    assert any(q["target_field"] == "customer_id" for q in m["plan"]["content"]["clarification_questions"])
    flow.decide(m, status=422)
    m = flow.edit(m, lambda ms: ms.append({"target_field": "customer_id", "source_field": "Ref",
                                           "transformations": [{"type": "string_to_integer"}]}))
    assert flow.decide(m)["status"] == "approved"


@pytest.mark.parametrize("text,message", [
    ("", "header row"), ("a,b\n", "header row"), ("a,,c\n1,2,3\n", "Column 2"), ("a,a\n1,2\n", "Repeated: a"),
    ("a,b\n1,2\n3\n", "Line 3"), ('a,b\n"1,2\n', "cannot be read"), (b"PK\x03\x04\x00\x00", "not a CSV"),
    ("source_record_id,a\nX,1\nX,2\n", "unique"), ("a\n" + "1\n" * 1001, "1001 records"),
])
def test_bad_files_are_refused_with_a_reason_and_change_nothing(client, text, message):
    before = client.get("/api/sources").json()
    assert message in upload(client, text, 422)["message"]
    assert client.get("/api/sources").json() == before


def test_encodings_delimiters_and_awkward_column_names():
    assert datasets.parse_csv("naïve;b\n1;2".encode("utf-8-sig"))[0] == ["naïve", "b"]
    assert datasets.parse_csv("name\nJosé".encode("cp1252"))[1] == [("ROW-0001", {"name": "José"})]
    columns, rows = datasets.parse_csv(b'seq,"x"") DROP TABLE t"\n1,2')
    assert columns == ["seq", 'x") DROP TABLE t'] and rows[0][1]["seq"] == "1"
    with pytest.raises(AppError):
        datasets.parse_csv(b"a" * (datasets.MAX_BYTES + 1))


def test_database_from_before_uploads_is_upgraded(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_DB_PATH", str(tmp_path / "old.db"))
    old = sqlite3.connect(tmp_path / "old.db")
    old.execute("CREATE TABLE migrations (id INTEGER PRIMARY KEY, name TEXT)")
    old.execute("INSERT INTO migrations VALUES (1, 'kept')")
    old.commit()
    old.close()
    conn = db.connect()
    db.init_schema(conn)
    db.init_schema(conn)
    assert tuple(conn.execute("SELECT name, dataset_id FROM migrations").fetchone()) == ("kept", None)
    conn.close()
