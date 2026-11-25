import json
import re
from pathlib import Path
from typing import Any

import pytest

from postings_pipeline import generate
from postings_pipeline.evaluate import evaluate, load_texts, main, replay_extractors
from postings_pipeline.extract import Extractor
from postings_pipeline.load import LoadError, load_labels
from postings_pipeline.provider import FakeProvider
from postings_pipeline.replay import record_model, write_replies


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("replay-eval")
    generate.write_dataset(path, generate.EVAL_SEED, generate.EVAL_SIZE)
    return path


def label_replies(folder: Path, change: dict[str, Any]) -> list[str]:
    labels = load_labels(folder)
    replies = []
    for ident in sorted(labels):
        fields = {k: v for k, v in labels[ident].items() if k != "id"}
        replies.append(json.dumps({**fields, **change}))
    return replies


@pytest.fixture(scope="module")
def saved_file(folder: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    texts = load_texts(folder)
    good = record_model(FakeProvider(label_replies(folder, {})), "good", texts)
    odd = label_replies(folder, {"seniority": "intern"})
    odd_saved = record_model(FakeProvider(odd), "odd", texts)
    target = tmp_path_factory.mktemp("saved")
    return write_replies(target, good + odd_saved)


def table(text: str, title: str) -> dict[str, list[str]]:
    blocks = {b.split(":")[0]: b for b in text.split("\n\n")}
    return {line.split()[0]: line.split()[1:] for line in blocks[title].split("\n")[2:]}


def test_record_model_saves_every_call_in_order(folder: Path) -> None:
    texts = load_texts(folder)
    saved = record_model(FakeProvider(label_replies(folder, {})), "m", texts)
    assert len(saved) == 500
    assert [s.posting_id for s in saved] == sorted(texts)
    assert {s.attempt for s in saved} == {1}
    assert {s.prompt_version for s in saved} == {"v1"}


def test_replay_scores_equal_the_live_scores(folder: Path, saved_file: Path) -> None:
    live = Extractor(FakeProvider(label_replies(folder, {})), "good")
    from_live = evaluate(folder, {"good": live})
    from_replay = evaluate(folder, replay_extractors(saved_file, ["good"]))
    assert from_replay == from_live
    for family in ("A", "H"):
        for key, values in table(from_replay, f"good, family {family}").items():
            assert values[1:] == ["1.000", "1.000"], key


def test_replay_scores_each_model_apart(folder: Path, saved_file: Path) -> None:
    text = evaluate(folder, replay_extractors(saved_file, []))
    assert [t for t in table(text, "good, family A")] == [
        t for t in table(text, "odd, family A")
    ]
    odd = table(text, "odd, family H")
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    labels = load_labels(folder)
    held = [e["id"] for e in plan["postings"] if e["family"] == "H"]
    same = [i for i in held if labels[i]["seniority"] == "intern"]
    assert 0 < len(same) < len(held)
    assert odd["seniority"][0] == f"{len(same) / len(held):.3f}"
    assert odd["remote_policy"][0] == "1.000"
    assert table(text, "good, family H")["seniority"][0] == "1.000"


def test_model_filter_scores_one_model(folder: Path, saved_file: Path) -> None:
    text = evaluate(folder, replay_extractors(saved_file, ["odd"]))
    assert "odd, family A" in text
    assert "good, family A" not in text
    assert "regex, family A" in text


def test_unknown_model_is_a_load_error(saved_file: Path) -> None:
    with pytest.raises(
        LoadError,
        match="^" + re.escape("replies.jsonl: no replies for model nope") + "$",
    ):
        replay_extractors(saved_file, ["nope"])


def test_main_prints_models_from_the_file(
    folder: Path, saved_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(folder), "--replies", str(saved_file)]) == 0
    out = capsys.readouterr().out
    for title in ("regex", "good", "odd"):
        assert f"{title}, family A: " in out
        assert f"{title}, family H: " in out


def test_main_model_flag(
    folder: Path, saved_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [str(folder), "--replies", str(saved_file), "--model", "good"]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "good, family H" in out
    assert "odd, family H" not in out


def test_main_model_needs_replies(folder: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main([str(folder), "--model", "good"])
    assert stop.value.code == 2


def test_main_missing_replies_file(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(folder), "--replies", str(tmp_path / "replies.jsonl")]) == 1
    assert capsys.readouterr().err == "error: replies.jsonl: cannot read file\n"


def test_main_replies_for_other_data_is_a_clean_error(
    saved_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other"
    generate.write_dataset(other, generate.TUNING_SEED, generate.EVAL_SIZE)
    assert main([str(other), "--replies", str(saved_file)]) == 1
    err = capsys.readouterr().err
    assert re.fullmatch(
        r"error: no saved reply for model (good|odd), prompt [0-9a-f]{12}, "
        r"call 1 \(saved: 0\)\n",
        err,
    )
