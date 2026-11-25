import json
import re
from typing import Any

from jsonschema import Draft202012Validator

from postings_pipeline.schema import LABEL_FIELDS, load_schema, salary_errors

THINK = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL)
WHOLE_FLOATS = ("salary_min", "salary_max", "years_experience")
MAX_REPLY = 100_000
MAX_ERRORS = 5


class ReplyError(ValueError):
    pass


def field_validator() -> Draft202012Validator:
    full = load_schema()
    small = {
        "type": "object",
        "additionalProperties": False,
        "required": list(LABEL_FIELDS),
        "properties": {key: full["properties"][key] for key in LABEL_FIELDS},
    }
    return Draft202012Validator(small)


_VALIDATOR = field_validator()


def find_object(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            start = text.find("{", start + 1)
            continue
        return dict(value)
    raise ReplyError("no JSON object found in the reply")


def parse_reply(reply: str) -> dict[str, Any]:
    if len(reply) > MAX_REPLY:
        raise ReplyError(f"the reply is longer than {MAX_REPLY} characters")
    text = THINK.sub("", reply)
    return find_object(text)


def check_fields(fields: dict[str, Any]) -> list[str]:
    errors = []
    for error in _VALIDATOR.iter_errors(fields):
        path = "/".join(str(p) for p in error.absolute_path) or "(reply)"
        errors.append(f"{path}: {error.message[:80]}")
    errors += salary_errors(fields.get("salary_min"), fields.get("salary_max"))
    return sorted(errors)[:MAX_ERRORS]


def read_reply(reply: str) -> dict[str, Any]:
    fields = parse_reply(reply)
    for key in WHOLE_FLOATS:
        value = fields.get(key)
        if isinstance(value, float) and value.is_integer():
            fields[key] = int(value)
    errors = check_fields(fields)
    if errors:
        raise ReplyError("; ".join(errors))
    return fields
