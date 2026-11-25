import json
import random
from datetime import date
from pathlib import Path
from typing import Any

from postings_pipeline import pipeline
from postings_pipeline.export import write_export
from postings_pipeline.report import write_report
from postings_pipeline.schema import validate_record

Data = tuple[list[dict[str, object]], list[dict[str, object]], dict[str, Any]]


def inputs(data: Data) -> tuple[list[dict[str, object]], dict[str, Any], date]:
    postings, labels, plan = data
    by_id = {str(row["id"]): row for row in labels}
    return list(postings), by_id, date.fromisoformat(plan["as_of"])


def test_eval_run_report_and_export(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    result = pipeline.run(postings, labels, as_of)
    assert result.report == {
        "counts": {
            "kept": 435,
            "exact_duplicate": 25,
            "near_duplicate": 20,
            "repost": 20,
            "stale_among_kept": 20,
        },
        "failed": [],
    }
    assert len(result.records) == 435
    assert all(validate_record(r) == [] for r in result.records)


def test_exported_ids_are_the_kept_ones_and_stale_are_included(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    plan = eval_set[2]
    exported = {r["id"] for r in pipeline.run(postings, labels, as_of).records}
    stale = {e["id"] for e in plan["postings"] if e["expected_stale"]}
    assert len(stale) == 20
    assert stale <= exported
    for entry in plan["postings"]:
        if entry["case"] in {"hard_negative", "stale", "boundary_60"}:
            assert entry["id"] in exported


def test_a_long_title_is_left_out_and_listed_not_truncated(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    wanted = next(e["id"] for e in eval_set[2]["postings"] if e["case"] == "stale")
    target = next(p for p in postings if p["id"] == wanted)
    changed = [{**p, "title": "x" * 201} if p is target else p for p in postings]
    result = pipeline.run(changed, labels, as_of)
    assert wanted not in {r["id"] for r in result.records}
    assert not any(len(str(r["title"])) > 200 for r in result.records)
    reason = "title: '" + "x" * 192
    assert result.report["failed"] == [{"id": wanted, "reason": reason}]
    counts = result.report["counts"]
    assert isinstance(counts, dict)
    assert counts["kept"] == 435


def test_missing_labels_and_missing_fields_are_listed(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    kept = [r["id"] for r in pipeline.run(postings, labels, as_of).records]
    first, second = str(kept[0]), str(kept[1])
    fewer = {k: v for k, v in labels.items() if k != first}
    fewer[second] = {k: v for k, v in labels[second].items() if k != "skills"}
    result = pipeline.run(postings, fewer, as_of)
    assert result.report["failed"] == sorted(
        [
            {"id": first, "reason": "no labels for this posting"},
            {"id": second, "reason": "missing label field skills"},
        ],
        key=lambda row: row["id"],
    )
    assert len(result.records) == 433


def test_a_bad_salary_order_is_listed(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    first = next(
        str(r["id"])
        for r in pipeline.run(postings, labels, as_of).records
        if r["salary_min"] is not None
    )
    bad = {**labels, first: {**labels[first], "salary_min": 900000, "salary_max": 5}}
    result = pipeline.run(postings, bad, as_of)
    assert result.report["failed"] == [
        {"id": first, "reason": "salary: salary_min must not be above salary_max"}
    ]


def test_duplicates_without_labels_are_not_failures(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    kept_ids = {r["id"] for r in pipeline.run(postings, labels, as_of).records}
    only_kept = {k: v for k, v in labels.items() if k in kept_ids}
    assert len(only_kept) == 435
    assert len(only_kept) < len(labels)
    result = pipeline.run(postings, only_kept, as_of)
    assert result.report["failed"] == []
    assert len(result.records) == 435


def test_report_holds_only_counts_and_failures(eval_set: Data) -> None:
    postings, labels, as_of = inputs(eval_set)
    report = pipeline.run(postings, labels, as_of).report
    assert sorted(report) == ["counts", "failed"]
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert sorted(counts) == [
        "exact_duplicate",
        "kept",
        "near_duplicate",
        "repost",
        "stale_among_kept",
    ]


def files(
    out: Path, data: Data, order: random.Random | None = None
) -> dict[str, bytes]:
    postings, labels, as_of = inputs(data)
    if order:
        order.shuffle(postings)
    result = pipeline.run(postings, labels, as_of)
    write_export(out, result.records)
    write_report(out, result.report)
    return {p.name: p.read_bytes() for p in out.iterdir()}


def test_rerun_and_shuffled_input_give_byte_equal_files(
    tmp_path: Path, eval_set: Data
) -> None:
    first = files(tmp_path / "one", eval_set)
    second = files(tmp_path / "two", eval_set)
    third = files(tmp_path / "three", eval_set, random.Random(5))
    assert sorted(first) == [
        "NOTICE.txt",
        "bulk.ndjson",
        "postings.json",
        "report.json",
    ]
    assert first == second == third
    assert json.loads(first["report.json"])["counts"]["kept"] == 435
