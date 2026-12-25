import json
import math
import re
from functools import lru_cache
from pathlib import Path

from .rules import Match

MODEL_FILE = Path(__file__).with_name("column_model.json")
FULL_NAME = "full_name"
OTHER = "other"
MIN_CONFIDENCE = 0.5
STATUS_WORDS = {"active", "inactive", "pending", "suspended", "closed", "blocked", "frozen", "enabled", "disabled", "new"}
SEGMENT_WORDS = {"standard", "premium", "enterprise", "basic", "vip", "gold", "silver", "business", "personal", "regular"}
DATE = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}.*|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|(19|20)\d{2}(0\d|1[0-2])[0-3]\d")
PHONE = re.compile(r"[+(]?\d[\d\s().+-]{6,18}")
VALUE_TESTS = {
    "at": lambda v: "@" in v,
    "digits": str.isdigit,
    "mixed": lambda v: any(c.isdigit() for c in v) and any(c.isalpha() for c in v),
    "date": lambda v: bool(DATE.fullmatch(v)),
    "phone": lambda v: bool(PHONE.fullmatch(v)) and not DATE.fullmatch(v) and sum(c.isdigit() for c in v) >= 8,
    "two_letters": lambda v: len(v) == 2 and v.isalpha(),
    "one_word": lambda v: len(v) > 2 and v.isalpha(),
    "words": lambda v: len(v.split()) > 1 and not any(c.isdigit() for c in v),
    "status": lambda v: v.lower() in STATUS_WORDS,
    "segment": lambda v: v.lower() in SEGMENT_WORDS,
    "age_range": lambda v: v.isdigit() and 10 <= int(v) <= 110,
}


def words(name: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    return [w for w in re.split(r"[^a-z0-9]+", spaced.lower()) if w]


def features(name: str, values: list) -> list[str]:
    parts = words(name)
    joined = f"^{''.join(parts)}$"
    found = {f"word:{w}" for w in parts} | {f"name:{joined}"}
    found |= {f"gram:{joined[i:i + n]}" for n in (3, 4) for i in range(len(joined) - n + 1)}
    texts = [str(v).strip() for v in values if v is not None and str(v).strip()]
    if not texts:
        return sorted(found | {"value:none"})
    for test, check in VALUE_TESTS.items():
        share = sum(check(t) for t in texts) / len(texts)
        found.add(f"value:{test}:{'most' if share >= 0.7 else 'some' if share >= 0.2 else 'few'}")
    length = sum(map(len, texts)) / len(texts)
    found.add(f"length:{min(int(length // 2), 12)}")
    distinct = len(set(texts)) / len(texts)
    found.add(f"distinct:{'all' if distinct > 0.95 else 'many' if distinct > 0.5 else 'few'}")
    return sorted(found)


def softmax(scores: list[float]) -> list[float]:
    top = max(scores)
    powers = [math.exp(s - top) for s in scores]
    total = sum(powers)
    return [p / total for p in powers]


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(MODEL_FILE.read_text(encoding="utf-8"))


def predict(name: str, values: list, model: dict | None = None) -> dict[str, float]:
    model = model or load()
    scores = list(model["bias"])
    for f in features(name, values):
        for i, w in enumerate(model["weights"].get(f, ())):
            scores[i] += w
    return dict(zip(model["labels"], softmax(scores)))


def assign(columns: dict[str, list]) -> dict[str, tuple[str, float]]:
    ranked = sorted(((p, column, label) for column, values in columns.items()
                     for label, p in predict(column, values).items() if label != OTHER and p >= MIN_CONFIDENCE),
                    key=lambda r: (-r[0], r[1]))
    chosen: dict[str, tuple[str, float]] = {}
    for p, column, label in ranked:
        chosen.setdefault(label, (column, p))
    return chosen


def choose(columns: dict[str, list], targets: list[str]) -> dict[str, Match]:
    found = assign(columns)
    out = {}
    for target in targets:
        whole_name = target in ("first_name", "last_name") and target not in found and FULL_NAME in found
        label = FULL_NAME if whole_name else target
        if label in found:
            column, p = found[label]
            reason = f"The trained model recognised '{column}' as {label.replace('_', ' ')}, {p:.0%} sure."
            out[target] = Match(column, reason, p, whole_name)
    return out
