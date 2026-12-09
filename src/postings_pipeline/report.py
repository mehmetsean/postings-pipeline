import json
from pathlib import Path

from postings_pipeline.dedup import EXACT, KEEP, NEAR, REPOST, Decision

REPORT_NAME = "report.json"
REASON_LIMIT = 200


def build_report(
    decisions: dict[str, Decision], failed: list[tuple[str, str]]
) -> dict[str, object]:
    outcomes = [d.outcome for d in decisions.values()]
    counts = {
        "kept": outcomes.count(KEEP),
        "exact_duplicate": outcomes.count(EXACT),
        "near_duplicate": outcomes.count(NEAR),
        "repost": outcomes.count(REPOST),
        "stale_among_kept": sum(1 for d in decisions.values() if d.stale),
    }
    rows = [{"id": i, "reason": r[:REASON_LIMIT]} for i, r in sorted(failed)]
    return {"counts": counts, "failed": rows}


def write_report(out: Path, report: dict[str, object]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    (out / REPORT_NAME).write_text(text, encoding="utf-8", newline="\n")
