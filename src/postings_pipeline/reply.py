import json
import re
from typing import Any

from jsonschema import Draft202012Validator

from postings_pipeline.schema import LABEL_FIELDS, load_schema, salary_errors

THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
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


def find_object(text: str) -> object:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            start = text.find("{", start + 1)
            continue
        return value
    raise ReplyError("no JSON object found in the reply")


def parse_reply(reply: str) -> dict[str, Any]:
    text = THINK.sub("", reply)
    value = find_object(text)
    if not isinstance(value, dict):
        raise ReplyError("the reply is not a JSON object")
    return value


def check_fields(fields: dict[str, Any]) -> list[str]:
    errors = []
    for error in _VALIDATOR.iter_errors(fields):
        path = "/".join(str(p) for p in error.absolute_path) or "(reply)"
        errors.append(f"{path}: {error.message[:80]}")
    errors += salary_errors(fields.get("salary_min"), fields.get("salary_max"))
    return sorted(errors)[:MAX_ERRORS]


def read_reply(reply: str) -> dict[str, Any]:
    fields = parse_reply(reply)
    errors = check_fields(fields)
    if errors:
        raise ReplyError("; ".join(errors))
    return fields
