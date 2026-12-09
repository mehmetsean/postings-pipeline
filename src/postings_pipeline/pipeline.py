from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from postings_pipeline.config import DEDUP_THRESHOLD, STALE_LIMIT_DAYS
from postings_pipeline.dedup import KEEP, classify
from postings_pipeline.export import build_record
from postings_pipeline.load import LoadError, short
from postings_pipeline.normalize import Normalized, normalize
from postings_pipeline.outcome import Outcome
from postings_pipeline.report import build_report
from postings_pipeline.schema import LABEL_FIELDS, validate_record
from postings_pipeline.state import content_hash

Extract = Callable[[str], Outcome]


@dataclass(frozen=True)
class Result:
    records: list[dict[str, object]]
    report: dict[str, object]
    hashes: dict[str, str]


def fields_for(
    clean: Normalized,
    labels: dict[str, dict[str, object]],
    extract: Extract | None,
) -> tuple[dict[str, object], str]:
    if extract is None:
        if clean.id not in labels:
            return {}, "no labels for this posting"
        found: dict[str, object] = labels[clean.id]
    else:
        outcome = extract(clean.description)
        if outcome.fields is None:
            return {}, outcome.reason
        found = outcome.fields
    absent = [key for key in LABEL_FIELDS if key not in found]
    if absent:
        return {}, f"missing label field {absent[0]}"
    return found, ""


def run(
    postings: list[dict[str, object]],
    labels: dict[str, dict[str, object]],
    as_of: date,
    threshold: float = DEDUP_THRESHOLD,
    stale_limit: int = STALE_LIMIT_DAYS,
    extract: Extract | None = None,
) -> Result:
    cleaned = [normalize(p) for p in postings]
    raw = {str(p["id"]): p for p in postings}
    decisions = classify(cleaned, as_of, threshold, stale_limit)
    for clean in sorted(cleaned, key=lambda c: c.id):
        if decisions[clean.id].outcome == KEEP and clean.posted_date > as_of:
            raise LoadError(
                f"posting {short(clean.id)} has posted_date {clean.posted_date} "
                f"after the as-of date {as_of}"
            )
    records: list[dict[str, object]] = []
    failed: list[tuple[str, str]] = []
    hashes: dict[str, str] = {}
    for clean in sorted(cleaned, key=lambda c: c.id):
        if decisions[clean.id].outcome != KEEP:
            continue
        found, reason = fields_for(clean, labels, extract)
        if reason:
            failed.append((clean.id, reason))
            continue
        record = build_record(clean, raw[clean.id], found)
        errors = validate_record(record)
        if errors:
            failed.append((clean.id, "; ".join(errors)))
        else:
            records.append(record)
            hashes[clean.id] = content_hash(clean.description)
    return Result(records, build_report(decisions, failed), hashes)
