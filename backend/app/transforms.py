import re
from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

DATE_FORMATS = {
    "YYYY-MM-DD": ("%Y-%m-%d", r"\d{4}-\d{2}-\d{2}"),
    "MM/DD/YYYY": ("%m/%d/%Y", r"\d{2}/\d{2}/\d{4}"),
    "DD/MM/YYYY": ("%d/%m/%Y", r"\d{2}/\d{2}/\d{4}"),
    "DD-MM-YYYY": ("%d-%m-%Y", r"\d{2}-\d{2}-\d{4}"),
    "YYYY/MM/DD": ("%Y/%m/%d", r"\d{4}/\d{2}/\d{2}"),
    "YYYYMMDD": ("%Y%m%d", r"\d{8}"),
}
DateFormat = Literal["YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY", "DD-MM-YYYY", "YYYY/MM/DD", "YYYYMMDD"]
SQLITE_MAX_INT = 2**63 - 1


class TransformError(Exception):
    pass


class _T(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DirectCopy(_T):
    type: Literal["direct_copy"]


class StringToInteger(_T):
    type: Literal["string_to_integer"]


class IntegerToString(_T):
    type: Literal["integer_to_string"]


class SplitFullName(_T):
    type: Literal["split_full_name"]
    part: Literal["first", "last"]


class TrimWhitespace(_T):
    type: Literal["trim_whitespace"]


class Uppercase(_T):
    type: Literal["uppercase"]


class Lowercase(_T):
    type: Literal["lowercase"]


class DefaultValue(_T):
    type: Literal["default_value"]
    value: Annotated[int, Field(strict=True)] | Annotated[str, Field(strict=True, min_length=1, max_length=200)]


class DateFormatConversion(_T):
    type: Literal["date_format"]
    input_format: DateFormat
    output_format: DateFormat = "YYYY-MM-DD"


Transformation = Annotated[
    Union[DirectCopy, StringToInteger, IntegerToString, SplitFullName, TrimWhitespace,
          Uppercase, Lowercase, DefaultValue, DateFormatConversion],
    Field(discriminator="type"),
]

CATALOG = [
    {"type": "direct_copy", "label": "Direct copy", "input": "any", "output": "same", "params": {},
     "description": "Copies the value unchanged."},
    {"type": "string_to_integer", "label": "String to integer", "input": "string", "output": "integer", "params": {},
     "description": "Accepts only an optional sign followed by digits. Decimals and separators are rejected."},
    {"type": "integer_to_string", "label": "Integer to string", "input": "integer", "output": "string", "params": {},
     "description": "Writes the integer as decimal text."},
    {"type": "split_full_name", "label": "Split full name", "input": "string", "output": "string",
     "params": {"part": ["first", "last"]},
     "description": "First = first word. Last = all remaining words, empty when there is only one word."},
    {"type": "trim_whitespace", "label": "Trim whitespace", "input": "string", "output": "string", "params": {},
     "description": "Removes leading and trailing whitespace."},
    {"type": "uppercase", "label": "Uppercase", "input": "string", "output": "string", "params": {},
     "description": "Converts text to uppercase."},
    {"type": "lowercase", "label": "Lowercase", "input": "string", "output": "string", "params": {},
     "description": "Converts text to lowercase."},
    {"type": "default_value", "label": "Default value", "input": "any", "output": "same",
     "params": {"value": "string or integer"},
     "description": "Replaces a missing or blank value. With no source field it supplies a constant."},
    {"type": "date_format", "label": "Date format conversion", "input": "string", "output": "date",
     "params": {"input_format": list(DATE_FORMATS), "output_format": list(DATE_FORMATS)},
     "description": "Parses with one exact input format and writes another. Target dates need YYYY-MM-DD."},
]
SUPPORTED_TYPES = [t["type"] for t in CATALOG]


def is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _need_str(value, label: str) -> str:
    if not isinstance(value, str):
        raise TransformError(f"{label} expects text but received {type(value).__name__}")
    return value


def apply(t, value):
    if isinstance(t, DefaultValue):
        return t.value if is_blank(value) else value
    if value is None or isinstance(t, DirectCopy):
        return value
    if isinstance(t, IntegerToString):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TransformError(f"'{value}' is not an integer")
        return str(value)
    text = _need_str(value, t.type)
    if isinstance(t, TrimWhitespace):
        return text.strip()
    if isinstance(t, Uppercase):
        return text.upper()
    if isinstance(t, Lowercase):
        return text.lower()
    if is_blank(text):
        return None
    if isinstance(t, StringToInteger):
        if not re.fullmatch(r"[+-]?[0-9]+", text) or len(text) > 20 or abs(int(text)) > SQLITE_MAX_INT:
            raise TransformError(f"'{text}' is not a whole number")
        return int(text)
    if isinstance(t, SplitFullName):
        words = text.split()
        return words[0] if t.part == "first" else (" ".join(words[1:]) or None)
    if isinstance(t, DateFormatConversion):
        fmt, pattern = DATE_FORMATS[t.input_format]
        try:
            if not re.fullmatch(pattern, text, re.ASCII):
                raise ValueError
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            raise TransformError(f"'{text}' is not a valid {t.input_format} date") from None
        out = DATE_FORMATS[t.output_format][0].replace("%Y", f"{parsed.year:04d}")
        return parsed.strftime(out)
    raise TransformError(f"Unsupported transformation: {t.type}")


def chain_output_type(source_type: str | None, chain) -> tuple[str | None, str | None]:
    current = source_type
    for t in chain:
        spec = next(c for c in CATALOG if c["type"] == t.type)
        if isinstance(t, DefaultValue):
            value_type = "integer" if isinstance(t.value, int) else "string"
            if current is None:
                current = value_type
            elif current != value_type and not (current == "date" and value_type == "string"):
                return None, f"default value is {value_type} but the field is {current} at that step"
            continue
        if current is None:
            return None, f"{t.type} needs a source field or a preceding default value"
        if spec["input"] != "any" and spec["input"] != ("string" if current == "date" else current):
            return None, f"{t.type} expects {spec['input']} input but receives {current}"
        if isinstance(t, DateFormatConversion):
            current = "date" if t.output_format == "YYYY-MM-DD" else "string"
        elif spec["output"] != "same":
            current = "date" if current == "date" and t.type in ("trim_whitespace", "uppercase", "lowercase") else spec["output"]
    return current, None
