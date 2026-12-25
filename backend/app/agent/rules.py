from .tools import Toolbox

FULL_NAME = ["fullname", "customername", "clientname", "contactname", "name"]
ALIASES = {
    "customer_id": ["custid", "customerid", "customerno", "customernumber", "custno", "clientid", "accountid", "id"],
    "first_name": ["fname", "givenname", "forename", *FULL_NAME],
    "last_name": ["lname", "surname", "familyname", *FULL_NAME],
    "email": ["emailaddr", "emailaddress", "mail", "contactemail"],
    "phone": ["phoneno", "phonenumber", "telephone", "mobile", "mobileno", "mobilenumber", "contactno", "contactnumber"],
    "age": ["ageyears", "customerage"],
    "signup_date": ["signupdt", "signupdate", "signup", "joindate", "joineddate", "joined", "dateofjoining",
                    "registrationdate", "registeredon", "createdat", "createddate"],
    "country_code": ["countrycd", "country", "nation"],
    "postal_code": ["zip", "zipcode", "postcode", "pincode", "pin"],
    "status": ["acctstatus", "accountstatus", "customerstatus"],
    "loyalty_points": ["loyaltypts", "points", "rewardpoints"],
    "customer_segment": ["segment", "tier", "customertype"],
}


def normalize(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def match(target: str, by_name: dict[str, str]) -> str | None:
    return next((by_name[a] for a in [normalize(target), *ALIASES.get(target, [])] if a in by_name), None)


def count(n: int, noun: str, one: str = "", many: str = "") -> str:
    return f"{n} {noun}{'' if n == 1 else 's'} {one if n == 1 else many}".strip()


def run(toolbox: Toolbox) -> None:
    schema = toolbox.call("inspect_source_schema")
    source = [f["name"] for f in schema["fields"]]
    by_name = {normalize(f): f for f in reversed(source)}
    target = toolbox.call("inspect_target_schema")["fields"]
    toolbox.call("list_transformations")
    toolbox.call("sample_source_records", {"limit": 10})
    profiles: dict[str, dict] = {}
    mappings, risks, questions = [], [], []

    def risk(severity, field, message):
        risks.append({"severity": severity, "target_field": field, "message": message})

    def ask(field, question):
        questions.append({"target_field": field, "question": question})

    for t in target:
        name = t["name"]
        src = match(name, by_name)
        if src is None:
            if t["required"] and t.get("enum"):
                value = t["enum"][0]
                mappings.append({"target_field": name, "transformations": [{"type": "default_value", "string_value": value}],
                                 "confidence": 0.4, "rationale": f"No source field matches. Uses the constant '{value}'."})
                risk("high", name, f"Required field with no source equivalent. Every record would receive '{value}'.")
                ask(name, f"Is '{value}' the right {name} for all migrated customers? Allowed: {', '.join(t['enum'])}.")
            elif t["required"]:
                risk("high", name, "Required field, but no source column has a matching name. Map it by hand before approval.")
                ask(name, f"Which source column holds {name}?")
            continue
        if src not in profiles:
            profiles[src] = toolbox.call("profile_source_field", {"field": src})
        p = profiles[src]
        chain, why, confidence = [], [f"'{src}' matches '{name}' by name."], 0.95
        filled = p["total"] - p["blank"]
        if p["type"] == "string":
            chain.append({"type": "trim_whitespace"})
            if p["padded_whitespace"]:
                why.append(f"{count(p['padded_whitespace'], 'value', 'has', 'have')} extra spaces.")
        if name in ("first_name", "last_name") and normalize(src) in FULL_NAME:
            chain.append({"type": "split_full_name", "part": name.split("_")[0]})
            confidence = 0.85
            why.append("Splits the combined name.")
            if name == "last_name" and p["single_word"]:
                risk("medium", name, f"{count(p['single_word'], 'record', 'has', 'have')} a one-word name, which leaves last_name empty. The engine will reject them.")
                ask(name, "How should customers with a single-word name be handled? They are rejected unless a default is set.")
        elif t["type"] == "integer" and p["type"] == "string":
            chain.append({"type": "string_to_integer"})
            bad = filled - p["integer_like"]
            why.append("Text must become an integer.")
            if bad:
                confidence = 0.85
                risk("medium", name, f"{count(bad, 'value')} cannot be read as a whole number and will be rejected. Examples: {', '.join(p['non_integer_examples'])}.")
        elif t["type"] == "string" and p["type"] == "integer":
            chain.append({"type": "integer_to_string"})
            why.append("Number must become text.")
            if name == "postal_code":
                risk("low", name, "The source stores postal codes as numbers. Leading zeros were already lost and cannot be recovered.")
        elif t["type"] == "date":
            formats = p["date_format_matches"]
            best = max(formats, key=formats.get) if formats else "YYYY-MM-DD"
            chain.append({"type": "date_format", "input_format": best, "output_format": "YYYY-MM-DD"})
            bad = filled - formats.get(best, 0)
            why.append(f"{formats.get(best, 0)} of {filled} values parse as {best}.")
            if bad:
                risk("medium", name, f"{count(bad, 'value')} cannot be read as a {best} date and will be rejected.")
            rivals = [f for f, n in formats.items() if f != best and n > filled * 0.2]
            if rivals:
                confidence = 0.8
                ask(name, f"Many dates also fit {' and '.join(rivals)}. Can you confirm the source uses {best}?")
        if t.get("format") == "country" and p["contains_lowercase"]:
            chain.append({"type": "uppercase"})
            why.append("Country codes are uppercased.")
        if (t.get("format") == "email" or t.get("enum")) and p["contains_uppercase"]:
            chain.append({"type": "lowercase"})
            why.append("Values are lowercased.")
        if name == "loyalty_points" and p["blank"]:
            chain.append({"type": "default_value", "integer_value": 0})
            why.append(f"{count(p['blank'], 'blank value', 'becomes', 'become')} 0.")
            ask(name, "Do blank loyalty points mean zero, or unknown? The plan currently writes 0.")
        elif t["required"] and p["blank"]:
            risk("medium", name, f"{count(p['blank'], 'record', 'has', 'have')} no {src} and will be rejected.")
        if t.get("unique") and p["distinct"] < filled:
            risk("medium", name, f"{src} has {count(filled - p['distinct'], 'repeated value')}. Later duplicates will be quarantined.")
        mappings.append({"target_field": name, "source_field": src, "transformations": chain or [{"type": "direct_copy"}],
                         "confidence": confidence, "rationale": " ".join(why)})

    unused = sorted(set(source) - {m.get("source_field") for m in mappings})
    if unused:
        risk("low", None, f"These source fields have no target and will not be migrated: {', '.join(unused)}.")
        ask(None, f"Can {', '.join(unused)} be dropped, or must it be archived elsewhere?")
    toolbox.call("validate_mappings", {"mappings": mappings})
    toolbox.call("submit_plan", {
        "summary": f"Maps {len(mappings)} of {len(target)} target fields from {schema['name']} to customers. "
                   f"Found {len(risks)} risks and {len(questions)} open questions.",
        "mappings": mappings, "risks": risks, "clarification_questions": questions})
    if toolbox.plan is None:
        raise RuntimeError("The rule-based planner produced an invalid plan: " + str(toolbox.steps[-1]["result"]))
