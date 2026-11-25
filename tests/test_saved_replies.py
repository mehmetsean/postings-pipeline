import re
from collections import defaultdict
from pathlib import Path

import pytest

from postings_pipeline import generate
from postings_pipeline.evaluate import evaluate, load_texts, replay_extractors
from postings_pipeline.prompt import PROMPT_VERSION, build_prompt
from postings_pipeline.replay import SavedReply, load_replies, models_in, prompt_hash
from postings_pipeline.reply import ReplyError, read_reply
from postings_pipeline.textcheck import bad_chars

ROOT = Path(__file__).resolve().parents[1]
REPLIES = ROOT / "data" / "replies.jsonl"
BENCHMARK = ROOT / "docs" / "benchmark.md"
MODELS = ["llama3.2:3b", "qwen3:8b"]
FIELDS = 7


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("saved")
    generate.write_dataset(path, generate.EVAL_SEED, generate.EVAL_SIZE)
    return path


@pytest.fixture(scope="module")
def saved() -> list[SavedReply]:
    return load_replies(REPLIES)


def by_posting(saved: list[SavedReply], model: str) -> dict[str, list[SavedReply]]:
    found: dict[str, list[SavedReply]] = defaultdict(list)
    for item in saved:
        if item.model == model:
            found[item.posting_id].append(item)
    return found


def test_file_is_small_ascii_and_has_a_notice() -> None:
    raw = REPLIES.read_bytes()
    assert 0 < len(raw) < 1_000_000
    assert raw.decode("ascii").endswith("\n")
    assert bad_chars(raw.decode("ascii")) == []
    assert (REPLIES.parent / "NOTICE.txt").is_file()


def test_both_models_cover_every_posting(saved: list[SavedReply], folder: Path) -> None:
    assert models_in(saved) == MODELS
    ids = sorted(load_texts(folder))
    assert len(ids) == generate.EVAL_SIZE
    for model in MODELS:
        assert sorted(by_posting(saved, model)) == ids


def test_lines_are_in_posting_order_with_numbered_attempts(
    saved: list[SavedReply],
) -> None:
    for model in MODELS:
        lines = [s for s in saved if s.model == model]
        assert [s.posting_id for s in lines] == sorted(s.posting_id for s in lines)
        for ident, items in by_posting(saved, model).items():
            assert [s.attempt for s in items] == list(range(1, len(items) + 1)), ident
            assert {s.prompt_version for s in items} == {PROMPT_VERSION}


def test_models_are_stored_in_one_block_each(saved: list[SavedReply]) -> None:
    order = [s.model for s in saved]
    assert order == sorted(order, key=MODELS.index)


def test_first_prompt_hashes_match_the_posting_text(
    saved: list[SavedReply], folder: Path
) -> None:
    texts = load_texts(folder)
    for model in MODELS:
        for ident, items in by_posting(saved, model).items():
            want = prompt_hash(build_prompt(texts[ident]))
            assert items[0].prompt_sha256 == want, (model, ident)


def test_a_posting_has_fewer_than_three_attempts_only_after_a_good_reply(
    saved: list[SavedReply],
) -> None:
    short = 0
    for model in MODELS:
        for _ident, items in by_posting(saved, model).items():
            if len(items) < 3:
                short += 1
                read_reply(items[-1].reply)
                for earlier in items[:-1]:
                    with pytest.raises(ReplyError):
                        read_reply(earlier.reply)
    assert short > 0


def parse_table(text: str) -> dict[tuple[str, str, str], list[str]]:
    found: dict[tuple[str, str, str], list[str]] = {}
    for line in text.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and re.fullmatch(r"[AH]", cells[1]):
            found[(cells[0], cells[1], cells[2])] = cells[3:]
    return found


def printed_table(text: str) -> dict[tuple[str, str, str], list[str]]:
    found: dict[tuple[str, str, str], list[str]] = {}
    for block in text.split("\n\n"):
        lines = block.split("\n")
        match = re.fullmatch(r"(.+), family ([AH]): \d+ postings, \d+ failed", lines[0])
        assert match is not None
        assert lines[0].endswith(" 0 failed")
        for line in lines[2:]:
            cells = line.split()
            found[(match.group(1), match.group(2), cells[0])] = cells[1:]
    return found


def test_benchmark_numbers_equal_the_scoring_script(folder: Path) -> None:
    text = evaluate(folder, replay_extractors(REPLIES, []))
    printed = printed_table(text)
    written = parse_table(BENCHMARK.read_text(encoding="utf-8"))
    assert len(printed) == 3 * 2 * FIELDS
    assert written == printed
    for model in MODELS:
        assert f"`{model}`" in BENCHMARK.read_text(encoding="utf-8")


def test_every_saved_reply_is_used_by_the_replay(
    saved: list[SavedReply], folder: Path
) -> None:
    extractors = replay_extractors(REPLIES, [])
    evaluate(folder, extractors)
    for model in MODELS:
        used = extractors[model].model_calls
        assert used == len([s for s in saved if s.model == model])
