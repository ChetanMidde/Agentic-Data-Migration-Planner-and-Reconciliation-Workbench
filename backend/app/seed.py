import argparse
import csv
import random
from datetime import date, timedelta

from . import config, db, samples
from .catalog import SOURCE_FIELDS, TARGET_FIELDS
from .errors import AppError

FIRST = "Aarav Priya Rohan Ananya James Olivia Liam Emma Noah Sophia Mateo Camila Lucas Mia Yuki Hana Omar Layla Chen Mei Ivan Elena Kofi Amara".split()
LAST = "Sharma Patel Reddy Iyer Smith Johnson Brown Garcia Martinez Tanaka Sato Hassan Ali Wang Li Petrov Novak Mensah Okafor Silva Costa Schmidt Weber Dubois".split()
COUNTRIES = "US IN GB CA DE JP BR AU FR SG".split()


def generate_source(count: int = 300) -> list[dict]:
    rng = random.Random(42)
    rows = []
    for i in range(1, count + 1):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        cid = 10000 + i
        signup = date(2016, 1, 1) + timedelta(days=rng.randrange(3200))
        rows.append({
            "source_record_id": f"SRC-{i:04d}", "cust_id": str(cid),
            "full_name": f"{first} {last}", "email_addr": f"{first}.{last}.{cid}@Example.com",
            "phone_no": f"+1-555-{rng.randrange(100, 999)}-{rng.randrange(1000, 9999)}",
            "age": str(rng.randrange(18, 85)), "signup_dt": signup.strftime("%m/%d/%Y"),
            "country_cd": rng.choice(COUNTRIES).lower() if i % 3 == 0 else rng.choice(COUNTRIES),
            "zip": str(rng.randrange(10000, 99999)),
            "acct_status": rng.choice(["Active", "ACTIVE", "active", "Inactive", "pending"]),
            "loyalty_pts": "" if i % 7 == 0 else str(rng.randrange(0, 5000)),
            "notes": "Prefers email" if i % 11 == 0 else "",
        })
    for i in range(4, count, 25):
        rows[i]["full_name"] = f"  {rows[i]['full_name']} "
        rows[i]["email_addr"] = f" {rows[i]['email_addr']} "
    defects = [
        (11, "email_addr", ""), (57, "email_addr", ""), (133, "cust_id", ""), (201, "signup_dt", ""),
        (88, "full_name", "Madonna"), (164, "full_name", "Prince"), (240, "country_cd", ""),
        (22, "age", "forty"), (97, "age", "N/A"), (180, "cust_id", "10181-A"), (149, "loyalty_pts", "1,250"),
        (35, "signup_dt", "2021-13-45"), (120, "signup_dt", "02/30/2020"), (222, "signup_dt", "14/08/2019"),
        (66, "age", "212"), (190, "email_addr", "not-an-email"), (77, "acct_status", "Suspended"),
        (260, "country_cd", "USA"),
    ]
    for idx, column, value in defects:
        rows[idx][column] = value
    for idx, original in [(140, 40), (175, 75), (270, 170), (285, 85)]:
        rows[idx] = {**rows[original], "source_record_id": rows[idx]["source_record_id"]}
    rows[210]["email_addr"] = rows[110]["email_addr"].upper()
    return rows


def generate_target(source: list[dict]) -> list[dict]:
    rows = []
    for i in range(1, 13):
        rows.append({"customer_id": 5000 + i, "first_name": FIRST[i], "last_name": LAST[i],
                     "email": f"existing.{i}@example.com", "phone": f"+1-555-010-{1000 + i}", "age": 25 + i,
                     "signup_date": f"2015-{i:02d}-15", "country_code": COUNTRIES[i % 10],
                     "postal_code": str(20000 + i), "status": "active", "loyalty_points": i * 100,
                     "customer_segment": ["standard", "premium", "enterprise"][i % 3]})
    for row, idx in zip(rows, (50, 100, 150)):
        row["customer_id"] = int(source[idx]["cust_id"])
        row["email"] = source[idx]["email_addr"].strip().lower()
    return rows


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_source(conn, rows: list[dict]) -> None:
    if len(rows) > config.MAX_SOURCE_RECORDS:
        raise AppError(422, "dataset_too_large",
                       f"The source dataset has {len(rows)} records; the limit is {config.MAX_SOURCE_RECORDS}.")
    columns = ["source_record_id", "seq", *SOURCE_FIELDS]
    values = []
    for seq, row in enumerate(rows, 1):
        record = {**row, "seq": seq, "zip": int(row["zip"]) if str(row.get("zip") or "").strip() else None}
        values.append([record[c] for c in columns])
    conn.executemany(
        f"INSERT INTO source_customers ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})", values)


def load_target(conn, rows: list[dict]) -> None:
    columns = list(TARGET_FIELDS)
    conn.executemany(
        f"INSERT INTO target_customers ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})",
        [[row[c] if row[c] != "" else None for c in columns] for row in rows])


def ensure_seeded(conn) -> bool:
    db.init_schema(conn)
    samples.load(conn)
    with db.transaction(conn):
        if conn.execute("SELECT COUNT(*) FROM source_customers").fetchone()[0]:
            return False
        load_source(conn, read_csv(config.SOURCE_CSV))
        load_target(conn, read_csv(config.TARGET_CSV))
    return True


def reset(conn) -> None:
    conn.execute("PRAGMA foreign_keys = OFF")
    names = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    with db.transaction(conn):
        for name in names:
            conn.execute(f'DROP TABLE "{name}"')
    conn.execute("PRAGMA foreign_keys = ON")
    ensure_seeded(conn)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the database if it is empty.")
    parser.add_argument("--reset", action="store_true", help="delete all data and history, then load again")
    parser.add_argument("--generate", action="store_true", help="rewrite the synthetic CSV files")
    args = parser.parse_args()
    if args.generate:
        source = generate_source()
        write_csv(config.SOURCE_CSV, source)
        write_csv(config.TARGET_CSV, generate_target(source))
        print(f"Wrote {config.SOURCE_CSV.name} and {config.TARGET_CSV.name}")
        return
    conn = db.connect()
    try:
        if args.reset:
            reset(conn)
            print("Database reset and seeded.")
        else:
            print("Database seeded." if ensure_seeded(conn) else "Database already has data; nothing changed.")
        print(f"Location: {config.db_path()}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
