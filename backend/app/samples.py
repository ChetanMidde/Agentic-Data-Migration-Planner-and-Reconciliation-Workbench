import csv
import random
from datetime import date, timedelta

from . import config, datasets
from .db import transaction

SAMPLES = ["online_store_customers.csv", "bank_customers.csv", "gym_members.csv", "hotel_guests.csv",
           "telecom_subscribers.csv"]


def load(conn) -> None:
    with transaction(conn):
        have = {r[0] for r in conn.execute("SELECT sample_key FROM datasets WHERE sample_key IS NOT NULL")}
        for name in SAMPLES:
            if name not in have:
                columns, records = datasets.parse_csv((config.SAMPLES_DIR / name).read_bytes())
                datasets.insert(conn, columns, records, name, "DataFlow AI", sample_key=name)


FIRST = "Arjun Diya Kabir Meera Oliver Amelia George Isla Hugo Clara Diego Lucia Ren Sakura Tariq Zara Wei Lin Pavel Irina Kwame Abena Finn Freya".split()
LAST = "Gupta Nair Verma Joshi Taylor Walker Hughes Clarke Moreau Laurent Romero Vega Kimura Mori Rahman Khan Zhang Liu Volkov Orlov Boateng Asante Larsen Berg".split()
COUNTRIES = "US IN GB CA DE JP BR AU FR SG".split()


def _people(seed: int, first_id: int, count: int, tag: str, date_format: str):
    rng = random.Random(seed)
    for n in range(count):
        first, last, number = rng.choice(FIRST), rng.choice(LAST), first_id + n
        yield {
            "n": n + 1, "id": str(number), "first": first, "last": last, "name": f"{first} {last}",
            "email": f"{first}.{last}.{number}@{tag}.example.com", "phone": f"+1-555-{rng.randrange(100, 999)}-{rng.randrange(1000, 9999)}",
            "age": str(rng.randrange(18, 85)),
            "date": (date(2015, 1, 1) + timedelta(days=rng.randrange(3800))).strftime(date_format),
            "country": rng.choice(COUNTRIES), "zip": f"{rng.randrange(100, 99999):05d}",
            "status": rng.choice(["Active", "ACTIVE", "active", "Inactive", "Pending"]),
            "points": str(rng.randrange(0, 5000)), "segment": rng.choice(["Standard", "Standard", "Premium", "Enterprise"]),
            "blank_points": n % 4 == 0, "pick": rng.randrange(3),
        }


def generate() -> dict[str, tuple[str, list[dict]]]:
    store = [{"Customer ID": p["id"], "Customer Name": p["name"], "Email Address": p["email"], "Mobile Number": p["phone"],
              "Age": p["age"], "Registration Date": p["date"], "Country": p["country"], "Zip Code": p["zip"],
              "Account Status": p["status"], "Reward Points": p["points"], "Customer Type": p["segment"]}
             for p in _people(1, 20001, 120, "store", "%Y-%m-%d")]
    store[9]["Customer Name"] = f"  {store[9]['Customer Name']} "
    store[17]["Email Address"] = ""
    store[34]["Customer Name"] = "Cher"
    store[52]["Age"] = "unknown"
    store[71]["Registration Date"] = "2022-02-30"
    store[88]["Customer Type"] = "VIP"
    store[101] = dict(store[20])

    bank = [{"Client ID": p["id"], "First Name": p["first"], "Surname": p["last"], "E-mail": p["email"], "Telephone": p["phone"],
             "Date of Joining": p["date"], "Country": p["country"].lower() if p["n"] % 3 == 0 else p["country"],
             "Pin Code": p["zip"], "Status": p["status"], "Branch": ["Main Street", "Airport", "Harbour"][p["pick"]]}
            for p in _people(2, 30001, 150, "bank", "%d/%m/%Y")]
    bank[12]["Client ID"] = "30013-B"
    bank[29]["Surname"] = ""
    bank[47]["E-mail"] = "no-email"
    bank[63]["Date of Joining"] = "31/04/2020"
    bank[80]["Country"] = "IND"
    bank[99]["Status"] = "Frozen"
    bank[118]["E-mail"] = bank[5]["E-mail"].upper()
    bank[140] = dict(bank[60])

    gym = [{"Customer No": p["id"], "Full Name": p["name"], "Contact Email": p["email"], "Contact No": p["phone"], "Age": p["age"],
            "Join Date": p["date"], "Country": p["country"], "Postcode": p["zip"], "Customer Status": p["status"],
            "Points": p["points"], "Tier": p["segment"]}
           for p in _people(3, 40001, 80, "gym", "%Y%m%d")]
    gym[7]["Age"] = "250"
    gym[25]["Join Date"] = ""
    gym[41]["Points"] = "1,500"
    gym[66] = dict(gym[30])

    hotel = [{"Account ID": p["id"], "Given Name": p["first"], "Family Name": p["last"], "Email": p["email"], "Phone Number": p["phone"],
              "Registered On": p["date"], "Nation": p["country"], "Postal Code": p["zip"], "Account Status": p["status"],
              "Loyalty Points": p["points"], "Room Preference": ["Quiet", "High floor", "Near lift"][p["pick"]]}
             for p in _people(4, 50001, 100, "hotel", "%d-%m-%Y")]
    hotel[14]["Given Name"] = ""
    hotel[38]["Registered On"] = "2021-05-06"
    hotel[55]["Nation"] = ""
    hotel[72]["Loyalty Points"] = "-20"
    hotel[90]["Email"] = hotel[3]["Email"]

    telecom = [{"source_record_id": f"TEL-{p['n']:04d}", "cust_no": p["id"], "contact_name": p["name"], "mail": p["email"], "mobile": p["phone"],
                "customer_age": p["age"], "signup_date": p["date"], "country": p["country"].lower(), "pin": p["zip"],
                "account_status": p["status"], "reward_points": "" if p["blank_points"] else p["points"],
                "data_plan": ["Basic", "Plus", "Unlimited"][p["pick"]]}
               for p in _people(5, 60001, 200, "telecom", "%m/%d/%Y")]
    telecom[10]["cust_no"] = ""
    telecom[33]["contact_name"] = "Ronaldo"
    telecom[58]["mail"] = "missing.at.example.com"
    telecom[77]["customer_age"] = "N/A"
    telecom[96]["signup_date"] = "13/13/2021"
    telecom[121]["account_status"] = "Suspended"
    telecom[143]["country"] = ""
    for copy, original in [(160, 60), (185, 85)]:
        telecom[copy] = {**telecom[original], "source_record_id": telecom[copy]["source_record_id"]}

    return dict(zip(SAMPLES, [(",", store), (";", bank), ("|", gym), ("\t", hotel), (",", telecom)]))


def main() -> None:
    config.SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for name, (separator, rows) in generate().items():
        with open(config.SAMPLES_DIR / name, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=separator)
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote {name}: {len(rows)} records")


if __name__ == "__main__":
    main()
