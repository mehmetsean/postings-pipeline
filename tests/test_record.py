import re
from pathlib import Path

import pytest

from postings_pipeline import generate
from postings_pipeline.provider import FakeProvider, Provider, ProviderError
from postings_pipeline.record import main, record
from postings_pipeline.replay import load_replies

GOOD = (
    '{"remote_policy": "remote", "seniority": "mid", "salary_min": null, '
    '"salary_max": null, "currency": "USD", "skills": [], "years_experience": null}'
)


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("record")
    generate.write_dataset(path, generate.EVAL_SEED, 30)
    return path


def fakes(model: str) -> Provider:
    return FakeProvider([GOOD] * 30)


def test_record_writes_after_each_model(folder: Path, tmp_path: Path) -> None:
    said: list[str] = []
    saved = record(folder, tmp_path / "out", ["a", "b"], fakes, said.append)
    assert len(saved) == 60
    assert said == [
        "recording a on 30 postings",
        "saved 30 replies so far",
        "recording b on 30 postings",
        "saved 60 replies so far",
    ]
    on_disk = load_replies(tmp_path / "out" / "replies.jsonl")
    assert on_disk == saved
    assert [s.model for s in on_disk] == ["a"] * 30 + ["b"] * 30
    assert (tmp_path / "out" / "NOTICE.txt").is_file()


def test_record_escapes_the_model_name(folder: Path, tmp_path: Path) -> None:
    said: list[str] = []
    record(folder, tmp_path / "out", ["a\x1bb"], fakes, said.append)
    assert said[0] == "recording a\\x1bb on 30 postings"


def test_first_model_stays_saved_when_the_second_fails(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def factory(model: str) -> Provider:
        return FakeProvider([GOOD] * (30 if model == "a" else 3))

    out = tmp_path / "out"
    assert (
        main([str(folder), "--out", str(out), "--model", "a", "--model", "b"], factory)
        == 1
    )
    err = capsys.readouterr().err
    assert err == "error: fake provider has no scripted reply left\n"
    assert [s.model for s in load_replies(out / "replies.jsonl")] == ["a"] * 30


def test_main_reports_a_bad_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path), "--model", "a"], fakes) == 1
    assert capsys.readouterr().err == "error: postings.jsonl: cannot read file\n"


def test_main_needs_a_model(folder: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main([str(folder)], fakes)
    assert stop.value.code == 2


def test_main_default_out_is_data(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main([str(folder), "--model", "a"], fakes) == 0
    assert len(load_replies(tmp_path / "data" / "replies.jsonl")) == 30


def test_script_wires_the_ollama_provider() -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "record_replies.py"
    text = script.read_text(encoding="utf-8")
    assert re.search(r"main\(None, OllamaProvider\)", text)


def test_the_same_model_twice_is_refused(folder: Path, tmp_path: Path) -> None:
    with pytest.raises(ProviderError, match="only once"):
        record(folder, tmp_path, ["a", "a"], fakes)
    assert not (tmp_path / "replies.jsonl").exists()


def test_main_reports_a_write_error(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    out = str(blocker / "out")
    assert main([str(folder), "--out", out, "--model", "a"], fakes) == 1
    err = capsys.readouterr().err
    assert err == "error: cannot write the replies: Not a directory\n"
