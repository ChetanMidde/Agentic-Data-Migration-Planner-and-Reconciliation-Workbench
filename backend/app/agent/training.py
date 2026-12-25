import json
import math
import random
from datetime import date, timedelta

from .model import FULL_NAME, MODEL_FILE, OTHER, features, predict, softmax

NAMES = {
    "customer_id": ["id", "customer id", "customer number", "customer no", "client id", "client number", "account id", "account number",
                    "member id", "member number", "user id", "subscriber id", "guest id", "patron id", "customer code", "customer ref",
                    "customer key", "record number", "reference number", "registration number"],
    "first_name": ["first name", "given name", "forename", "fname", "first", "christian name", "name first", "firstname", "given", "f name"],
    "last_name": ["last name", "surname", "family name", "lname", "last", "second name", "name last", "lastname", "family", "l name"],
    FULL_NAME: ["full name", "name", "customer name", "client name", "contact name", "member name", "guest name", "subscriber name",
                "account holder", "person name", "display name", "holder name", "complete name", "contact person"],
    "email": ["email", "email address", "e mail", "mail", "contact email", "email id", "mail address", "primary email", "electronic mail",
              "login email", "email addr"],
    "phone": ["phone", "phone number", "telephone", "mobile", "mobile number", "contact number", "cell", "cell phone", "tel", "phone no",
              "mobile no", "contact no", "telephone number", "whatsapp number", "landline"],
    "age": ["age", "age years", "customer age", "years old", "age in years", "current age", "person age", "age yrs"],
    "signup_date": ["signup date", "sign up date", "join date", "date joined", "joined", "registration date", "registered on", "created at",
                    "created date", "date created", "member since", "customer since", "enrolment date", "enrolled on", "start date",
                    "onboarding date", "date of joining", "opened on", "signup dt", "account opened"],
    "country_code": ["country", "country code", "nation", "country cd", "residence country", "country iso", "nationality code",
                     "home country", "iso country", "ctry"],
    "postal_code": ["postal code", "postcode", "zip", "zip code", "pin code", "pincode", "pin", "post code", "area pin", "mailing zip", "postal"],
    "status": ["status", "account status", "customer status", "state of account", "account state", "acct status", "member status",
               "current status", "activity status", "lifecycle status"],
    "loyalty_points": ["loyalty points", "points", "reward points", "rewards", "points balance", "loyalty balance", "bonus points",
                       "loyalty pts", "reward balance", "earned points", "loyalty score"],
    "customer_segment": ["segment", "customer segment", "tier", "customer type", "membership tier", "category", "customer class", "plan level",
                         "client type", "account tier", "membership level", "customer group", "account type"],
    OTHER: ["notes", "comments", "remarks", "gender", "sex", "date of birth", "birth date", "dob", "address", "street", "city", "town", "state",
            "region", "company", "employer", "job title", "occupation", "last login", "last order date", "last visit", "updated at",
            "modified date", "expiry date", "end date", "balance", "account balance", "total spent", "credit limit", "salary", "income", "orders",
            "order count", "language", "currency", "branch", "store", "favourite colour", "room preference", "data plan", "website", "url",
            "marketing consent", "newsletter", "title", "salutation", "middle name", "department", "source", "campaign", "height", "discount",
            "device", "ip address", "tax number", "passport", "latitude", "longitude", "photo", "description", "score", "quantity", "price",
            "product", "agent", "manager", "email verified", "outstanding balance", "wallet balance", "balance due", "phone type", "country name notes", "visits", "house number", "floor"],
}
PREFIXES = ["", "", "", "", "cust", "customer", "client", "user", "member", "acct", "usr", "src", "c"]
SHORT = {"customer": ["cust"], "number": ["no", "num", "nbr", "nr"], "account": ["acct", "acc"], "address": ["addr"], "date": ["dt"],
         "code": ["cd"], "points": ["pts"], "telephone": ["tel"], "country": ["ctry", "cntry"], "status": ["stat", "sts"]}
FIRST = "Asha Ben Cleo Dev Ella Femi Gita Hugo Iris Jon Kiran Lena Marco Nadia Otto Pia Quinn Rosa Sven Tara Uma Victor Wei Yara".split()
LAST = "Adams Bose Costa Diaz Evans Fischer Gupta Haddad Ito Jones Kaur Lopez Meyer Nair Okoye Park Quist Rossi Singh Tran".split()
COUNTRIES = "US IN GB CA DE JP BR AU FR SG IT ES NL ZA MX".split()
TOWNS = "London Pune Austin Berlin Osaka Lagos Lima Perth Lyon Leeds".split()
PHRASES = ["prefers email", "call after five", "met at the fair", "high floor", "near lift", "no preference", "moved house last year"]
DATES = ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y%m%d"]


def style(rng: random.Random, base: str) -> str:
    parts = base.split()
    prefix = rng.choice(PREFIXES)
    if prefix and parts[0] != prefix and base not in ("first", "last", "given", "family", "name"):
        parts = [prefix, *parts]
    parts = [rng.choice(SHORT[p]) if p in SHORT and rng.random() < 0.3 else p for p in parts]
    if rng.random() < 0.15:
        i = rng.randrange(len(parts))
        short = parts[i][0] + "".join(c for c in parts[i][1:] if c not in "aeiou")
        if len(short) > 2:
            parts[i] = short
    kind = rng.randrange(7)
    if kind == 0:
        return "_".join(parts)
    if kind == 1:
        return parts[0] + "".join(p.capitalize() for p in parts[1:])
    if kind == 2:
        return "".join(p.capitalize() for p in parts)
    if kind == 3:
        return " ".join(p.capitalize() for p in parts)
    if kind == 4:
        return "_".join(parts).upper()
    if kind == 5:
        return "".join(parts)
    return "-".join(parts)


def example_values(rng: random.Random, label: str, count: int = 20) -> list[str]:
    def number(low, high):
        return lambda: str(rng.randint(low, high))

    def day():
        return (date(2000, 1, 1) + timedelta(days=rng.randrange(9500))).strftime(date_format)

    date_format = rng.choice(DATES)
    start = rng.choice([1, 1000, 20000, 700000])
    ids = iter(range(start, start + 10 * count, rng.choice([1, 3, 7])))
    case = rng.choice([str.lower, str.capitalize, str.upper])
    makers = {
        "customer_id": lambda: str(next(ids)),
        "first_name": lambda: rng.choice(FIRST),
        "last_name": lambda: rng.choice(LAST),
        FULL_NAME: lambda: f"{rng.choice(FIRST)} {rng.choice(LAST)}",
        "email": lambda: f"{rng.choice(FIRST)}.{rng.randrange(999)}@{rng.choice(['mail', 'shop', 'example'])}.com",
        "phone": rng.choice([lambda: f"+1-555-{rng.randrange(100, 999)}-{rng.randrange(1000, 9999)}", number(6000000000, 9999999999),
                             lambda: f"{rng.randrange(10000, 99999)} {rng.randrange(10000, 99999)}"]),
        "age": number(18, 90),
        "signup_date": day,
        "country_code": lambda: case(rng.choice(COUNTRIES)),
        "postal_code": rng.choice([lambda: f"{rng.randrange(100, 99999):05d}", number(100000, 999999),
                                   lambda: f"{rng.choice('ABCEGLMNS')}{rng.randrange(1, 20)} {rng.randrange(1, 9)}{rng.choice('ABDEF')}X"]),
        "status": lambda: case(rng.choice(["active", "inactive", "pending", "active", "suspended"])),
        "loyalty_points": number(0, rng.choice([500, 5000, 20000])),
        "customer_segment": lambda: case(rng.choice(["standard", "premium", "enterprise", "standard"])),
        OTHER: rng.choice([lambda: rng.choice(PHRASES), lambda: rng.choice(TOWNS), day, number(0, 100), number(0, 90000),
                           lambda: f"{rng.uniform(0, 5000):.2f}", lambda: rng.choice(["yes", "no"]), lambda: rng.choice(["M", "F"]),
                           lambda: f"{rng.randrange(1, 99)} {rng.choice(TOWNS)} Road"]),
    }
    blank = rng.choice([0, 0, 0.05, 0.3])
    return ["" if rng.random() < blank else makers[label]() for _ in range(count)]


def make_examples(rng: random.Random, names: dict[str, list[str]], per_label: int) -> list[tuple[list[str], str]]:
    out = []
    for label, bases in names.items():
        for i in range(per_label * (4 if label == OTHER else 1)):
            name = style(rng, bases[i % len(bases)])
            if rng.random() < 0.12:
                name = rng.choice(["col", "field", "column", "attr", "x", "data"]) + str(rng.randrange(1, 40))
            values = example_values(rng, label) if rng.random() > 0.05 else []
            out.append((features(name, values), label))
    rng.shuffle(out)
    return out


def split_names() -> tuple[dict, dict]:
    known = {label: [b for i, b in enumerate(bases) if i % 5 != 4] for label, bases in NAMES.items()}
    unseen = {label: bases[4::5] for label, bases in NAMES.items()}
    return known, unseen


def train(examples, labels: list[str], epochs: int = 12) -> dict:
    counts: dict[str, int] = {}
    for found, _ in examples:
        for f in found:
            counts[f] = counts.get(f, 0) + 1
    weights = {f: [0.0] * len(labels) for f, n in counts.items() if n >= 3}
    bias = [0.0] * len(labels)
    index = {label: i for i, label in enumerate(labels)}
    for epoch in range(epochs):
        rate = 0.15 / math.sqrt(1 + epoch)
        for found, label in examples:
            rows = [weights[f] for f in found if f in weights]
            scores = [b + sum(r[i] for r in rows) for i, b in enumerate(bias)]
            for i, p in enumerate(softmax(scores)):
                step = rate * ((i == index[label]) - p)
                if abs(step) < 1e-5:
                    continue
                bias[i] += step
                for r in rows:
                    r[i] += step - rate * 0.0005 * r[i]
    return {"labels": labels, "bias": [round(b, 3) for b in bias],
            "weights": {f: [round(w, 2) for w in ws] for f, ws in sorted(weights.items()) if max(map(abs, ws)) >= 0.05}}


def accuracy(model: dict, seed: int = 99, per_name: int = 20) -> tuple[float, int]:
    rng, right, total = random.Random(seed), 0, 0
    for label, bases in split_names()[1].items():
        for base in bases:
            for _ in range(per_name):
                scores = predict(style(rng, base), example_values(rng, label), model)
                right += max(scores, key=scores.get) == label
                total += 1
    return right / total, total


def main() -> None:
    known, _ = split_names()
    model = train(make_examples(random.Random(7), known, 400), list(NAMES))
    score, total = accuracy(model)
    model = {"name": "column-matcher-1", "accuracy_on_unseen_names": round(score, 3), **model}
    MODEL_FILE.write_text(json.dumps(model, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"Saved {MODEL_FILE.name}: {len(model['weights'])} features, {MODEL_FILE.stat().st_size // 1024} KB")
    print(f"Correct on {score:.1%} of {total} columns whose names were not used in training")


if __name__ == "__main__":
    main()
