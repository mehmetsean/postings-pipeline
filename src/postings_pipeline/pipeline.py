from dataclasses import dataclass
from datetime import date

from postings_pipeline.config import DEDUP_THRESHOLD, STALE_LIMIT_DAYS
from postings_pipeline.dedup import KEEP, classify
from postings_pipeline.export import build_record
from postings_pipeline.normalize import normalize
from postings_pipeline.report import build_report
from postings_pipeline.schema import LABEL_FIELDS, validate_record


@dataclass(frozen=True)
class Result:
    records: list[dict[str, object]]
    report: dict[str, object]


def run(
    postings: list[dict[str, object]],
    labels: dict[str, dict[str, object]],
    as_of: date,
    threshold: float = DEDUP_THRESHOLD,
    stale_limit: int = STALE_LIMIT_DAYS,
) -> Result:
    cleaned = [normalize(p) for p in postings]
    raw = {str(p["id"]): p for p in postings}
    decisions = classify(cleaned, as_of, threshold, stale_limit)
    records: list[dict[str, object]] = []
    failed: list[tuple[str, str]] = []
    for clean in sorted(cleaned, key=lambda c: c.id):
        if decisions[clean.id].outcome != KEEP:
            continue
        if clean.id not in labels:
            failed.append((clean.id, "no labels for this posting"))
            continue
        absent = [key for key in LABEL_FIELDS if key not in labels[clean.id]]
        if absent:
            failed.append((clean.id, f"missing label field {absent[0]}"))
            continue
        record = build_record(clean, raw[clean.id], labels[clean.id])
        errors = validate_record(record)
        if errors:
            failed.append((clean.id, "; ".join(errors)))
        else:
            records.append(record)
    return Result(records, build_report(decisions, failed))
