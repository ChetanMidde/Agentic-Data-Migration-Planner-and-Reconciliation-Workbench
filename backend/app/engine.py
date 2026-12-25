import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date

from . import transforms
from .catalog import TARGET_FIELDS, UNIQUE_TARGET_FIELDS
from .schemas import FieldMapping, PlanContent

EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
DUPLICATE_CODES = {"duplicate_in_source", "duplicate_in_target"}


def canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_mappings(mappings: list[FieldMapping], source_fields: dict[str, dict]) -> list[dict]:
    issues: list[dict] = []

    def add(level, code, target, message):
        issues.append({"level": level, "code": code, "target_field": target, "message": message})

    seen: set[str] = set()
    for m in mappings:
        tgt = TARGET_FIELDS.get(m.target_field)
        if tgt is None:
            add("error", "unknown_target_field", m.target_field, f"'{m.target_field}' is not in the target schema.")
            continue
        if m.target_field in seen:
            add("error", "duplicate_mapping", m.target_field, f"'{m.target_field}' is mapped more than once.")
            continue
        seen.add(m.target_field)
        if m.source_field is not None and m.source_field not in source_fields:
            add("error", "unknown_source_field", m.target_field, f"'{m.source_field}' is not in the source schema.")
            continue
        src_type = source_fields[m.source_field]["type"] if m.source_field else None
        out, problem = transforms.chain_output_type(src_type, m.transformations)
        if problem:
            add("error", "incompatible_type", m.target_field, f"{m.target_field}: {problem}.")
        elif out != tgt["type"]:
            add("error", "incompatible_type", m.target_field,
                f"{m.target_field} needs {tgt['type']} but this mapping produces {out}.")
    for name, tgt in TARGET_FIELDS.items():
        if name not in seen:
            if tgt["required"]:
                add("error", "missing_required_mapping", name, f"Required target field '{name}' has no mapping.")
            else:
                add("warning", "optional_unmapped", name, f"Optional field '{name}' will be empty.")
    used = {m.source_field for m in mappings}
    for name in source_fields:
        if name not in used:
            add("warning", "source_unused", None, f"Source field '{name}' will not be migrated.")
    return issues


def blocking(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i["level"] == "error"]


@dataclass
class RecordResult:
    source_record_id: str
    source: dict
    target: dict
    errors: list[dict] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return not self.errors

    @property
    def is_duplicate(self) -> bool:
        return bool(self.errors) and all(e["code"] in DUPLICATE_CODES for e in self.errors)

    @property
    def record_hash(self) -> str:
        return canonical_hash(self.target)

    def as_dict(self) -> dict:
        return {"source_record_id": self.source_record_id, "accepted": self.accepted,
                "is_duplicate": self.is_duplicate, "source": self.source, "target": self.target,
                "errors": self.errors}


def _constraint_error(spec: dict, value) -> tuple[str, str] | None:
    kind = spec["type"]
    if kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return "invalid_type", f"expected an integer, got '{value}'"
        if "min" in spec and value < spec["min"]:
            return "constraint_violation", f"{value} is below the minimum of {spec['min']}"
        if "max" in spec and value > spec["max"]:
            return "constraint_violation", f"{value} is above the maximum of {spec['max']}"
        return None
    if not isinstance(value, str):
        return "invalid_type", f"expected text, got '{value}'"
    if kind == "date":
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
                raise ValueError
            date.fromisoformat(value)
        except ValueError:
            return "invalid_type", f"'{value}' is not a YYYY-MM-DD date"
        return None
    if "enum" in spec and value not in spec["enum"]:
        return "constraint_violation", f"'{value}' is not one of: {', '.join(spec['enum'])}"
    if spec.get("format") == "email" and not EMAIL.fullmatch(value):
        return "constraint_violation", f"'{value}' is not a valid email address"
    if spec.get("format") == "country" and not re.fullmatch(r"[A-Z]{2}", value):
        return "constraint_violation", f"'{value}' is not two uppercase letters"
    if "max_length" in spec and len(value) > spec["max_length"]:
        return "constraint_violation", f"longer than {spec['max_length']} characters"
    return None


def _transform_record(row: dict, mappings: dict[str, FieldMapping]) -> RecordResult:
    source = {k: v for k, v in row.items() if k != "source_record_id"}
    result = RecordResult(row["source_record_id"], source, {})
    for name, spec in TARGET_FIELDS.items():
        m = mappings.get(name)
        src = m.source_field if m else None
        original = source.get(src) if src else None
        value, failed_step = original, None

        def fail(code, message):
            result.errors.append({"target_field": name, "source_field": src, "code": code, "message": message,
                                  "source_value": original, "transformed_value": value, "failed_step": failed_step})

        result.target[name] = None
        try:
            for t in m.transformations if m else []:
                failed_step = t.type
                value = transforms.apply(t, value)
        except transforms.TransformError as exc:
            fail("invalid_type", str(exc))
            continue
        failed_step = None
        if transforms.is_blank(value):
            value = None
            if spec["required"]:
                fail("missing_required", f"required field '{name}' is empty")
            continue
        problem = _constraint_error(spec, value)
        if problem:
            fail(*problem)
        else:
            result.target[name] = value
    return result


def transform_and_validate(rows: list[dict], plan: PlanContent, existing: list[dict]) -> list[RecordResult]:
    mappings = {m.target_field: m for m in plan.mappings}
    in_target = {f: {r[f] for r in existing} for f in UNIQUE_TARGET_FIELDS}
    in_source: dict[str, dict] = {f: {} for f in UNIQUE_TARGET_FIELDS}
    results = []
    for row in rows:
        r = _transform_record(row, mappings)
        if r.accepted:
            for f in UNIQUE_TARGET_FIELDS:
                value = r.target[f]
                if value in in_target[f]:
                    code, where = "duplicate_in_target", "already exists in the target"
                elif value in in_source[f]:
                    code, where = "duplicate_in_source", f"was already used by source record {in_source[f][value]}"
                else:
                    continue
                m = mappings[f]
                r.errors.append({"target_field": f, "source_field": m.source_field, "code": code,
                                 "message": f"{f} '{value}' {where}",
                                 "source_value": r.source.get(m.source_field), "transformed_value": value,
                                 "failed_step": None})
            if r.accepted:
                for f in UNIQUE_TARGET_FIELDS:
                    in_source[f][r.target[f]] = r.source_record_id
        results.append(r)
    return results


def summarize(results: list[RecordResult]) -> dict:
    by_code: dict[str, int] = {}
    by_field: dict[str, int] = {}
    for r in results:
        for e in r.errors:
            by_code[e["code"]] = by_code.get(e["code"], 0) + 1
            by_field[e["target_field"]] = by_field.get(e["target_field"], 0) + 1
    accepted = sum(r.accepted for r in results)
    return {"source_count": len(results), "accepted": accepted, "rejected": len(results) - accepted,
            "duplicates": sum(r.is_duplicate for r in results), "errors_by_code": by_code, "errors_by_field": by_field}
