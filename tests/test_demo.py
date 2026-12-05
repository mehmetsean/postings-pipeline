import re
from pathlib import Path

import pytest

from postings_pipeline import demo, generate
from postings_pipeline.evaluate import Counts, Scores
from postings_pipeline.notice import NOTICE_TEXT
from postings_pipeline.schema import LABEL_FIELDS
from postings_pipeline.textcheck import bad_chars

ROOT = Path(__file__).resolve().parents[1]
REPLIES = ROOT / "data" / "replies.jsonl"
BENCHMARK = ROOT / "docs" / "benchmark.md"
COMMITTED = ROOT / "docs" / "demo" / "index.html"
EVIL = '<script>alert("x")</script> & "q"'


def small_scores() -> Scores:
    counts = Counts(total=4, exact=3, predicted=4, labeled=4, correct=3)
    return Scores({key: counts for key in LABEL_FIELDS}, 4, 1)


def small_data(title: str = "Title") -> demo.Data:
    row = demo.RunRow("regex", 10, 6, 1, 2, 1, 1, 5, 1)
    pair = demo.NearPair(
        kept_id="a1",
        other_id="b2",
        company="Acme",
        kept_title=title,
        other_title=title,
        score=0.75,
        shared=["one two three", "two three four"],
        union=4,
    )
    table = demo.Table("Bench", ["Method", "Seconds"], [["x", "1.0"]])
    return demo.Data(
        as_of="2026-01-01",
        total=10,
        extractors=["regex"],
        runs=[row],
        scores={"regex": {"A": small_scores(), "H": small_scores()}},
        pair=pair,
        tables=[table],
    )


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("demo")
    generate.write_dataset(path, generate.EVAL_SEED, generate.EVAL_SIZE)
    return path


@pytest.fixture(scope="module")
def real(folder: Path) -> demo.Data:
    return demo.collect(folder, REPLIES, BENCHMARK)


def test_escapes_text_from_data() -> None:
    page = demo.render(small_data(EVIL))
    assert "<script" not in page
    assert "&lt;script&gt;" in page
    assert "&amp;" in page
    assert "&quot;q&quot;" in page


def test_render_is_deterministic() -> None:
    assert demo.render(small_data()) == demo.render(small_data())


def test_page_has_no_external_calls() -> None:
    page = demo.render(small_data())
    allowed = "https://www.linkedin.com/in/mstuzunkan"
    for link in re.findall(r"""(?:href|src|action)\s*=\s*["']([^"']*)""", page):
        assert link == allowed or link.startswith("#")
    assert "<script" not in page
    assert "<link" not in page
    assert "<img" not in page
    assert "@import" not in page
    assert "url(" not in page
    assert re.findall(r"https?://[^\s\"'<]+", page) == [allowed]


def test_page_basics_for_access_and_phones() -> None:
    page = demo.render(small_data())
    assert '<html lang="en">' in page
    assert 'name="viewport"' in page
    assert "<main" in page
    assert 'class="skip"' in page
    assert page.count("<h1") == 1
    assert "synthetic data" in page.lower()
    assert NOTICE_TEXT.splitlines()[1] in page
    assert "gives no guarantee about the accuracy" in page
    assert bad_chars(page) == []


def test_empty_pair_is_shown_as_text() -> None:
    data = small_data()
    page = demo.render(
        demo.Data(
            data.as_of,
            data.total,
            data.extractors,
            data.runs,
            data.scores,
            None,
            data.tables,
        )
    )
    assert "No near duplicate" in page


def test_run_rows_match_hand_counts(real: demo.Data) -> None:
    assert [r.name for r in real.runs] == ["regex", "llama3.2:3b", "qwen3:8b"]
    for row in real.runs:
        assert row.read == generate.EVAL_SIZE == real.total
        assert row.kept + row.exact + row.near + row.repost == row.read
        assert row.exported + row.failed == row.kept
    regex, llama, qwen = real.runs
    assert regex.kept == llama.kept == qwen.kept
    assert regex.failed > qwen.failed


def test_scores_match_the_benchmark_table(real: demo.Data) -> None:
    text = BENCHMARK.read_text(encoding="utf-8")
    page = demo.render(real)
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 6 and cells[1] in ("A", "H") and cells[2] in LABEL_FIELDS:
            who, family, field, _, prec, rec = cells
            scores = real.scores[who][family].fields[field]
            assert demo.show(scores.precision()) == prec
            assert demo.show(scores.recall()) == rec
    assert page.count("<table") >= 5


def test_near_pair_is_a_real_pair(real: demo.Data) -> None:
    pair = real.pair
    assert pair is not None
    assert pair.kept_id != pair.other_id
    assert pair.score >= 0.5
    assert len(pair.shared) / pair.union == pytest.approx(pair.score)


def test_committed_page_is_current(real: demo.Data, tmp_path: Path) -> None:
    demo.write_demo(tmp_path, real)
    made = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert made == COMMITTED.read_text(encoding="utf-8")
    assert (tmp_path / "NOTICE.txt").read_text(encoding="utf-8") == NOTICE_TEXT
    again = tmp_path / "again"
    demo.write_demo(again, real)
    assert (again / "index.html").read_bytes() == (tmp_path / "index.html").read_bytes()


def test_table_reader_errors(tmp_path: Path) -> None:
    with pytest.raises(demo.DemoError):
        demo.read_table("# nothing\n", "Missing")
    text = "### T\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n\nafter\n"
    table = demo.read_table(text, "T")
    assert table.header == ["a", "b"]
    assert table.rows == [["1", "2"]]


def test_main_writes_the_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "d\x1bx"
    code = demo.main(["--out", str(out), "--work", str(tmp_path / "w")])
    assert code == 0
    assert (out / "index.html").is_file()
    assert (out / "NOTICE.txt").is_file()
    shown = f"{tmp_path}/d\\x1bx"
    want = f"wrote {shown}/index.html and {shown}/NOTICE.txt\n"
    assert capsys.readouterr().out == want


def test_headers_only_table_is_an_error() -> None:
    text = "### T\n\n| a | b |\n| --- | --- |\n"
    message = re.escape("benchmark.md: no table in section T")
    with pytest.raises(demo.DemoError, match=message):
        demo.read_table(text, "T")


def test_find_pair_none_when_no_pair_or_low_score(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    postings = demo.load_postings(folder)
    as_of = demo.load_as_of(folder)
    assert demo.find_pair([], as_of) is None
    assert demo.find_pair(postings, as_of) is not None
    monkeypatch.setattr(demo, "jaccard", lambda a, b: 0.0)
    assert demo.find_pair(postings, as_of) is None


def test_main_without_work_uses_a_temp_folder(tmp_path: Path) -> None:
    code = demo.main(["--out", str(tmp_path / "d")])
    assert code == 0
    assert (tmp_path / "d" / "index.html").is_file()


def test_main_reports_a_missing_benchmark(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "none.md"
    code = demo.main(["--out", str(tmp_path / "d"), "--benchmark", str(missing)])
    assert code == 1
    assert "error:" in capsys.readouterr().err


SHORT_REPLY = (
    "error: no saved reply for model llama3.2:3b, prompt 6a2b3b5205a5, "
    "call 1 (saved: 0)\n"
)


def short_replies(tmp_path: Path) -> Path:
    lines = REPLIES.read_text(encoding="utf-8").splitlines(keepends=True)
    path = tmp_path / "short.jsonl"
    path.write_text("".join(lines[:5]), encoding="utf-8")
    return path


def test_main_reports_an_incomplete_replies_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    options = ["--out", str(tmp_path / "d"), "--work", str(tmp_path / "w")]
    options += ["--replies", str(short_replies(tmp_path))]
    assert demo.main(options) == 1
    assert re.fullmatch(re.escape(SHORT_REPLY), capsys.readouterr().err)
    assert not (tmp_path / "d").exists()


def test_model_name_cannot_move_the_cache_out_of_the_work_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "w"
    generate.write_dataset(work, generate.EVAL_SEED, 30)
    row = (
        '{"model": "../../escape", "prompt_version": "v", "posting_id": "p", '
        f'"attempt": 1, "prompt_sha256": "{"0" * 64}", "reply": "x"}}\n'
    )
    replies = tmp_path / "r.jsonl"
    replies.write_text(row, encoding="utf-8")
    seen: list[tuple[Path, Path]] = []

    def stop(path: Path, folder: Path) -> None:
        seen.append((Path(path), folder))
        raise demo.DemoError("stop")

    monkeypatch.setattr(demo, "Cache", stop)
    with pytest.raises(demo.DemoError, match=r"^stop$"):
        demo.collect(work, replies, BENCHMARK)
    digest = "efbf103bcec54b370d5fdbcd97c853944c0e6bf61a446c27f2552c06847c5df6"
    assert seen == [(work / f"cache-{digest}.sqlite", work)]


def test_main_reports_a_benchmark_read_error_as_a_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "bench.md"
    folder.mkdir()
    options = ["--out", str(tmp_path / "o"), "--work", str(tmp_path / "w")]
    assert demo.main([*options, "--benchmark", str(folder)]) == 1
    assert capsys.readouterr().err == "error: bench.md: cannot read file\n"


def test_main_reports_a_write_error_without_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    options = ["--out", str(blocker / "d"), "--work", str(tmp_path / "w")]
    assert demo.main(options) == 1
    assert (
        capsys.readouterr().err == "error: cannot write the output: Not a directory\n"
    )
