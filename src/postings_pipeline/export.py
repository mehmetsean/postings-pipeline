import json
from pathlib import Path

from postings_pipeline.normalize import Normalized
from postings_pipeline.notice import write_notice
from postings_pipeline.schema import LABEL_FIELDS

BULK_NAME = "bulk.ndjson"
STATIC_NAME = "postings.json"


def tidy_skills(value: object) -> object:
    if isinstance(value, list) and all(isinstance(s, str) for s in value):
        return sorted({s.lower() for s in value})
    return value


def build_record(
    clean: Normalized, raw: dict[str, object], labels: dict[str, object]
) -> dict[str, object]:
    record: dict[str, object] = {
        "id": clean.id,
        "title": clean.title,
        "company": clean.company,
        "location": clean.location,
        "posted_date": raw["posted_date"],
        "source": raw["source"],
        "url": raw["url"],
        "description": clean.description,
    }
    for key in LABEL_FIELDS:
        record[key] = labels[key]
    record["skills"] = tidy_skills(record["skills"])
    if record["salary_min"] is None and record["salary_max"] is None:
        record["currency"] = "USD"
    return record


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def bulk_text(records: list[dict[str, object]]) -> str:
    lines = []
    for record in records:
        lines.append(dump({"index": {"_id": record["id"]}}))
        lines.append(dump(record))
    return "".join(line + "\n" for line in lines)


def static_text(records: list[dict[str, object]]) -> str:
    return json.dumps(records, ensure_ascii=False, indent=1) + "\n"


def write_export(out: Path, records: list[dict[str, object]]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / BULK_NAME).write_text(bulk_text(records), encoding="utf-8", newline="\n")
    (out / STATIC_NAME).write_text(static_text(records), encoding="utf-8", newline="\n")
    write_notice(out)
