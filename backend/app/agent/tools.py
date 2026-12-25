import re

from pydantic import ValidationError

from .. import engine
from ..catalog import TARGET_SCHEMA
from ..datasets import Source
from ..schemas import FieldMapping, PlanContent
from ..transforms import CATALOG, DATE_FORMATS, SUPPORTED_TYPES, DateFormatConversion, TransformError, apply, is_blank

MAX_SAMPLE = 20

_TRANSFORMATION = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": SUPPORTED_TYPES},
        "part": {"type": "string", "enum": ["first", "last"], "description": "split_full_name only"},
        "input_format": {"type": "string", "enum": list(DATE_FORMATS), "description": "date_format only"},
        "output_format": {"type": "string", "enum": list(DATE_FORMATS), "description": "date_format only"},
        "string_value": {"type": "string", "description": "default_value only, for text defaults"},
        "integer_value": {"type": "integer", "description": "default_value only, for integer defaults"},
    },
    "required": ["type"],
}
_MAPPINGS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "target_field": {"type": "string"},
            "source_field": {"type": "string", "description": "Omit to supply a constant with default_value"},
            "transformations": {"type": "array", "items": _TRANSFORMATION, "description": "Applied in order"},
            "confidence": {"type": "number", "description": "0 to 1"},
            "rationale": {"type": "string"},
        },
        "required": ["target_field", "transformations", "confidence", "rationale"],
    },
}
_NONE = {"type": "object", "properties": {}}

DECLARATIONS = [
    {"name": "inspect_source_schema", "description": "Get the source fields and types.", "parameters": _NONE},
    {"name": "inspect_target_schema", "description": "Get the target fields, types and constraints.", "parameters": _NONE},
    {"name": "sample_source_records", "description": f"Read up to {MAX_SAMPLE} source records spread across the dataset.",
     "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": ["limit"]}},
    {"name": "profile_source_field",
     "description": "Profile one source field over all records: blanks, integer-like values, matching date formats, examples.",
     "parameters": {"type": "object", "properties": {"field": {"type": "string"}}, "required": ["field"]}},
    {"name": "list_transformations", "description": "List the only transformations that exist.", "parameters": _NONE},
    {"name": "validate_mappings", "description": "Check mappings for unsupported transformations, type "
     "incompatibilities and missing required fields.",
     "parameters": {"type": "object", "properties": {"mappings": _MAPPINGS}, "required": ["mappings"]}},
    {"name": "submit_plan", "description": "Submit the final plan for human review. Call once, at the end.",
     "parameters": {
         "type": "object",
         "properties": {
             "summary": {"type": "string"},
             "mappings": _MAPPINGS,
             "risks": {"type": "array", "items": {
                 "type": "object",
                 "properties": {"severity": {"type": "string", "enum": ["low", "medium", "high"]},
                                "target_field": {"type": "string"}, "message": {"type": "string"}},
                 "required": ["severity", "message"]}},
             "clarification_questions": {"type": "array", "items": {
                 "type": "object",
                 "properties": {"question": {"type": "string"}, "target_field": {"type": "string"}},
                 "required": ["question"]}},
         },
         "required": ["summary", "mappings", "risks", "clarification_questions"]}},
]


class ToolError(Exception):
    pass


def _normalize(mappings) -> list[dict]:
    if not isinstance(mappings, list) or not all(isinstance(m, dict) for m in mappings):
        raise ToolError("mappings must be a list of objects")
    out = []
    for m in mappings:
        chain = []
        for t in m.get("transformations") or []:
            t = dict(t) if isinstance(t, dict) else {"type": t}
            text, number = t.pop("string_value", None), t.pop("integer_value", None)
            if t.get("type") == "default_value" and "value" not in t:
                t["value"] = number if number is not None else text
            chain.append(t)
        out.append({**m, "source_field": m.get("source_field") or None, "transformations": chain})
    return out


def _explain(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:10])


class Toolbox:
    def __init__(self, source: Source):
        self.source, self.fields, self.rows = source, source.fields, source.rows
        self.plan: PlanContent | None = None
        self.steps: list[dict] = []

    def call(self, name: str, args: dict | None = None) -> dict:
        args = args or {}
        handler = getattr(self, f"_{name}", None) if name in {d["name"] for d in DECLARATIONS} else None
        try:
            if handler is None:
                raise ToolError(f"Tool '{name}' does not exist.")
            result, ok = handler(**args), True
        except ToolError as exc:
            result, ok = {"error": str(exc)}, False
        except ValidationError as exc:
            result, ok = {"error": _explain(exc)}, False
        except (TypeError, ValueError):
            result, ok = {"error": f"Invalid arguments for {name}."}, False
        self.steps.append({"tool": name, "args": args, "ok": ok, "result": result})
        return result

    def _inspect_source_schema(self):
        return {**self.source.schema, "record_count": len(self.rows)}

    def _inspect_target_schema(self):
        return TARGET_SCHEMA

    def _list_transformations(self):
        return {"transformations": CATALOG}

    def _sample_source_records(self, limit=10):
        limit = max(1, min(int(limit), MAX_SAMPLE))
        step = max(1, len(self.rows) // limit)
        return {"records": [{k: r[k] for k in self.fields} for r in self.rows[::step][:limit]]}

    def _profile_source_field(self, field):
        if field not in self.fields:
            raise ToolError(f"'{field}' is not a source field.")
        values = [r[field] for r in self.rows]
        filled = [v for v in values if not is_blank(v)]
        texts = [v for v in filled if isinstance(v, str)]
        stripped = [t.strip() for t in texts]

        def parses(text, fmt):
            try:
                apply(DateFormatConversion(type="date_format", input_format=fmt), text)
                return True
            except TransformError:
                return False

        dates = {f: n for f in DATE_FORMATS if (n := sum(parses(t, f) for t in stripped))}
        not_integer = [t for t in stripped if not re.fullmatch(r"[+-]?[0-9]+", t)]
        return {
            "field": field, "type": self.fields[field]["type"], "total": len(values),
            "blank": len(values) - len(filled), "distinct": len(set(filled)),
            "integer_like": len(filled) - len(not_integer), "padded_whitespace": sum(t != t.strip() for t in texts),
            "contains_uppercase": sum(t != t.lower() for t in texts),
            "contains_lowercase": sum(t != t.upper() for t in texts),
            "single_word": sum(len(t.split()) == 1 for t in texts), "date_format_matches": dates,
            "examples": list(dict.fromkeys(filled))[:5], "non_integer_examples": list(dict.fromkeys(not_integer))[:5],
        }

    def _validate_mappings(self, mappings):
        parsed = [FieldMapping(**m) for m in _normalize(mappings)]
        issues = engine.check_mappings(parsed, self.fields)
        return {"valid": not engine.blocking(issues), "issues": issues}

    def _submit_plan(self, summary, mappings, risks=None, clarification_questions=None):
        plan = PlanContent(summary=summary, mappings=_normalize(mappings), risks=risks or [],
                           clarification_questions=clarification_questions or [])
        errors = [i for i in engine.blocking(engine.check_mappings(plan.mappings, self.fields))
                  if i["code"] != "missing_required_mapping"]
        if errors:
            raise ToolError("Plan rejected: " + " ".join(e["message"] for e in errors))
        self.plan = plan
        return {"accepted": True}
