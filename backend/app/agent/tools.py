import re

from pydantic import ValidationError

from .. import engine
from ..catalog import TARGET_SCHEMA
from ..datasets import Source
from ..schemas import FieldMapping, PlanContent
from ..transforms import CATALOG, DATE_FORMATS, DateFormatConversion, TransformError, apply, is_blank

MAX_SAMPLE = 20

TOOLS = ("inspect_source_schema", "inspect_target_schema", "sample_source_records", "profile_source_field",
         "list_transformations", "validate_mappings", "submit_plan")


class ToolError(Exception):
    pass


def _explain(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:10])


class Toolbox:
    def __init__(self, source: Source):
        self.source, self.fields, self.rows = source, source.fields, source.rows
        self.plan: PlanContent | None = None
        self.steps: list[dict] = []

    def call(self, name: str, args: dict | None = None) -> dict:
        args = args or {}
        handler = getattr(self, f"_{name}", None) if name in TOOLS else None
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
        parsed = [FieldMapping(**m) for m in mappings]
        issues = engine.check_mappings(parsed, self.fields)
        return {"valid": not engine.blocking(issues), "issues": issues}

    def _submit_plan(self, summary, mappings, risks=None, clarification_questions=None):
        plan = PlanContent(summary=summary, mappings=mappings, risks=risks or [],
                           clarification_questions=clarification_questions or [])
        errors = [i for i in engine.blocking(engine.check_mappings(plan.mappings, self.fields))
                  if i["code"] != "missing_required_mapping"]
        if errors:
            raise ToolError("Plan rejected: " + " ".join(e["message"] for e in errors))
        self.plan = plan
        return {"accepted": True}
