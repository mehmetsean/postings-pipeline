import http.client
import json
import re
import subprocess
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import cli, config, fetch
from postings_pipeline.adapters import SOURCES, AdapterError
from postings_pipeline.fetch import FetchError, Response, Throttle
from postings_pipeline.words import COMPANIES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
REPO = fetch.REPO_ROOT


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def read(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def throttle(self) -> Throttle:
        return Throttle(self.read, self.sleep)


class Fake:
    def __init__(self, clock: Clock, replies: list[Response]) -> None:
        self.clock = clock
        self.replies = replies
        self.urls: list[str] = []
        self.times: list[float] = []
        self.headers: list[dict[str, str]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> Response:
        self.urls.append(url)
        self.times.append(self.clock.now)
        self.headers.append(headers)
        if not self.replies:
            raise AssertionError("no reply left")
        return self.replies.pop(0)


def ok(body: str | bytes, **headers: str) -> Response:
    data = body.encode("utf-8") if isinstance(body, str) else body
    return Response(200, {k.replace("_", "-"): v for k, v in headers.items()}, data)


def pull(
    source: str, fake: Fake, clock: Clock, board: str = "example-board"
) -> list[dict[str, object]]:
    return fetch.fetch_postings(source, board, COMPANIES[0], fake, clock.throttle())


def gap(times: list[float]) -> list[float]:
    return [b - a for a, b in zip(times, times[1:], strict=False)]


def fixture_text(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def lever_page(count: int, start: int) -> str:
    row = json.loads(fixture_text("lever"))[0]
    rows = []
    for number in range(start, start + count):
        copy = dict(row)
        copy["id"] = f"posting-{number:04d}"
        rows.append(copy)
    return json.dumps(rows)


def test_the_gap_constant_allows_at_most_one_request_per_second() -> None:
    assert config.MIN_REQUEST_GAP >= 1.0
    assert config.MIN_REQUEST_GAP == 1.0


def test_first_request_does_not_wait_and_later_ones_keep_the_gap() -> None:
    clock = Clock()
    throttle = clock.throttle()
    throttle.wait()
    assert clock.sleeps == []
    clock.now += 0.25
    throttle.wait()
    assert clock.sleeps == [pytest.approx(0.75)]
    clock.now += 5
    throttle.wait()
    assert len(clock.sleeps) == 1


def test_lever_pages_are_one_second_apart() -> None:
    clock = Clock()
    replies = [ok(lever_page(100, 0)), ok(lever_page(100, 100)), ok(lever_page(7, 200))]
    fake = Fake(clock, replies)
    rows = pull("lever", fake, clock)
    assert len(rows) == 207
    assert len(fake.urls) == 3
    assert all(g >= config.MIN_REQUEST_GAP for g in gap(fake.times))
    assert fake.urls[1].endswith("&skip=100&limit=100")
    assert fake.urls[0] == (
        "https://api.lever.co/v0/postings/example-board?mode=json&skip=0&limit=100"
    )


def test_a_lever_board_with_more_pages_than_the_cap_is_an_error() -> None:
    clock = Clock()
    pages = [ok(lever_page(100, n * 100)) for n in range(config.MAX_PAGES)]
    fake = Fake(clock, pages)
    message = f"lever: more than {config.MAX_PAGES} pages"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        pull("lever", fake, clock)
    assert len(fake.urls) == config.MAX_PAGES


def test_greenhouse_and_ashby_use_one_documented_url() -> None:
    clock = Clock()
    fake = Fake(clock, [ok(fixture_text("greenhouse"))])
    rows = pull("greenhouse", fake, clock)
    assert len(rows) == 2
    assert fake.urls == [
        "https://boards-api.greenhouse.io/v1/boards/example-board/jobs?content=true"
    ]
    fake = Fake(clock, [ok(fixture_text("ashby"))])
    rows = pull("ashby", fake, clock)
    assert len(rows) == 2
    assert fake.urls == ["https://api.ashbyhq.com/posting-api/job-board/example-board"]


def test_every_request_names_the_tool_and_the_repo() -> None:
    clock = Clock()
    fake = Fake(clock, [ok("[]")])
    pull("lever", fake, clock)
    agent = fake.headers[0]["User-Agent"]
    assert agent == config.USER_AGENT
    assert "postings-pipeline" in agent
    assert "https://github.com/mehmetsean/postings-pipeline" in agent
    assert fake.headers[0]["Accept"] == "application/json"


def test_retry_after_on_a_429_is_waited_before_the_retry() -> None:
    clock = Clock()
    limited = Response(429, {"retry-after": "7"}, b"")
    fake = Fake(clock, [limited, ok("[]")])
    pull("lever", fake, clock)
    assert len(fake.urls) == 2
    assert gap(fake.times)[0] >= 7


def test_retry_after_on_a_good_reply_is_waited_before_the_next_page() -> None:
    clock = Clock()
    replies = [ok(lever_page(100, 0), retry_after="9"), ok("[]")]
    fake = Fake(clock, replies)
    pull("lever", fake, clock)
    assert gap(fake.times)[0] >= 9


LONG_WAIT = "lever: Retry-After asks for more than 60 seconds, fetch stopped"


def test_a_retry_after_of_zero_retries_after_the_request_gap() -> None:
    clock = Clock()
    fake = Fake(clock, [Response(429, {"retry-after": "0"}, b""), ok("[]")])
    pull("lever", fake, clock)
    assert len(fake.urls) == 2
    assert gap(fake.times) == [config.MIN_REQUEST_GAP]


def test_a_long_retry_after_on_the_last_429_ends_as_rate_limited() -> None:
    clock = Clock()
    short_wait = Response(429, {"retry-after": "2"}, b"")
    long_wait = Response(429, {"retry-after": "61"}, b"")
    replies = [short_wait] * (config.MAX_TRIES - 1) + [long_wait, ok("[]")]
    fake = Fake(clock, replies)
    message = f"lever: rate limited after {config.MAX_TRIES} tries"
    with pytest.raises(FetchError, match="^" + re.escape(message) + "$"):
        pull("lever", fake, clock)
    assert len(fake.urls) == config.MAX_TRIES
    assert gap(fake.times) == [2.0] * (config.MAX_TRIES - 1)


def test_a_retry_after_at_the_cap_is_waited() -> None:
    clock = Clock()
    limited = Response(429, {"retry-after": "60"}, b"")
    fake = Fake(clock, [limited, ok("[]")])
    pull("lever", fake, clock)
    assert gap(fake.times) == [60.0]


def test_a_retry_after_above_the_cap_stops_without_a_retry() -> None:
    for value in ("61", "100000", "1234567890", "9" * 5000):
        clock = Clock()
        fake = Fake(clock, [Response(429, {"retry-after": value}, b""), ok("[]")])
        with pytest.raises(FetchError, match="^" + re.escape(LONG_WAIT) + "$"):
            pull("lever", fake, clock)
        assert len(fake.urls) == 1


def test_a_long_retry_after_on_a_good_page_stops_before_the_next_page() -> None:
    clock = Clock()
    fake = Fake(clock, [ok(lever_page(100, 0), retry_after="61"), ok("[]")])
    with pytest.raises(FetchError, match="^" + re.escape(LONG_WAIT) + "$"):
        pull("lever", fake, clock)
    assert len(fake.urls) == 1


def test_a_long_retry_after_on_the_last_page_keeps_the_postings() -> None:
    clock = Clock()
    fake = Fake(clock, [ok("[]", retry_after="61")])
    assert pull("lever", fake, clock) == []
    assert len(fake.urls) == 1


def test_a_429_without_a_usable_header_waits_the_cap() -> None:
    clock = Clock()
    for header in ({}, {"retry-after": "soon"}, {"retry-after": "-3"}):
        clock.sleeps.clear()
        fake = Fake(clock, [Response(429, header, b""), ok("[]")])
        pull("lever", fake, clock)
        assert gap(fake.times)[0] >= config.MAX_WAIT


def test_remaining_zero_waits_before_the_next_request() -> None:
    clock = Clock()
    replies = [ok(lever_page(100, 0), x_ratelimit_remaining="0"), ok("[]")]
    fake = Fake(clock, replies)
    pull("lever", fake, clock)
    assert gap(fake.times)[0] >= config.MAX_WAIT


def test_remaining_above_zero_does_not_add_a_wait() -> None:
    clock = Clock()
    replies = [ok(lever_page(100, 0), x_ratelimit_remaining="5"), ok("[]")]
    fake = Fake(clock, replies)
    pull("lever", fake, clock)
    assert gap(fake.times)[0] == config.MIN_REQUEST_GAP


def test_repeated_429_gives_up_with_a_clean_error() -> None:
    clock = Clock()
    limited = [
        Response(429, {"retry-after": "1"}, b"") for _ in range(config.MAX_TRIES)
    ]
    fake = Fake(clock, limited)
    message = "lever: rate limited after 3 tries"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        pull("lever", fake, clock)
    assert len(fake.urls) == config.MAX_TRIES


def test_other_statuses_are_clean_errors() -> None:
    for status in (301, 403, 404, 500):
        clock = Clock()
        fake = Fake(clock, [Response(status, {}, b"")])
        message = f"greenhouse: status {status}"
        with pytest.raises(FetchError, match=re.escape(message) + "$"):
            pull("greenhouse", fake, clock)
        assert len(fake.urls) == 1


def test_bad_bytes_and_bad_json_are_clean_errors() -> None:
    clock = Clock()
    fake = Fake(clock, [ok(b"\xff\xfe")])
    with pytest.raises(FetchError, match=re.escape("ashby: reply is not UTF-8") + "$"):
        pull("ashby", fake, clock)
    fake = Fake(clock, [ok("not json")])
    with pytest.raises(FetchError, match=re.escape("ashby: not valid JSON") + "$"):
        pull("ashby", fake, clock)
    fake = Fake(clock, [ok('{"nothing": 1}')])
    with pytest.raises(
        AdapterError, match=re.escape("ashby: missing field jobs") + "$"
    ):
        pull("ashby", fake, clock)
    fake = Fake(clock, [ok("{}")])
    with pytest.raises(
        FetchError, match=re.escape("lever: top level is not a list") + "$"
    ):
        pull("lever", fake, clock)


def test_a_fixture_only_source_is_refused_before_any_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "LIVE_ALLOWED", {"greenhouse": True, "lever": False})
    clock = Clock()
    fake = Fake(clock, [])
    message = "lever is fixture-only, live fetch refused"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        pull("lever", fake, clock)
    message = "ashby is fixture-only, live fetch refused"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        pull("ashby", fake, clock)
    assert fake.urls == []


def test_every_listed_source_is_allowed_today_and_matches_the_readers() -> None:
    assert sorted(config.LIVE_ALLOWED) == sorted(SOURCES)


def test_unknown_source_is_refused() -> None:
    clock = Clock()
    with pytest.raises(FetchError, match=re.escape("unknown source workday") + "$"):
        pull("workday", Fake(clock, []), clock)
    with pytest.raises(FetchError, match=re.escape("unknown source a\\nb") + "$"):
        pull("a\nb", Fake(clock, []), clock)


@pytest.mark.parametrize(
    "board",
    ["", "..", ".hidden", "a/b", "a b", "a?x=1", "a#b", "x" * 65, "é", "a@b", "a\n"],
)
def test_odd_board_tokens_are_refused(board: str) -> None:
    clock = Clock()
    fake = Fake(clock, [])
    with pytest.raises(FetchError, match=re.escape("board token is not valid") + "$"):
        pull("lever", fake, clock, board)
    assert fake.urls == []


def test_a_board_token_of_64_characters_is_accepted() -> None:
    clock = Clock()
    fake = Fake(clock, [ok("[]")])
    pull("lever", fake, clock, "a" * 64)
    assert len(fake.urls) == 1


def test_out_path_inside_the_repo_is_refused(tmp_path: Path) -> None:
    target = REPO / "fetch-out-test"
    message = "--out must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(target)
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(REPO)
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(REPO / "docs" / ".." / "tests")
    assert not target.exists()


def test_out_path_through_a_symlink_into_the_repo_is_refused(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(REPO / "docs")
    message = "--out must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(link / "newfolder")
    assert not (REPO / "docs" / "newfolder").exists()
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(link)


def test_out_file_that_is_a_symlink_into_the_repo_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    target = REPO / "docs" / "fetch-test-target.jsonl"
    (out / fetch.OUT_NAME).symlink_to(target)
    message = f"{fetch.OUT_NAME} must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(out)
    assert not target.exists()


def test_out_that_is_a_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "plain"
    path.write_text("x", encoding="utf-8")
    with pytest.raises(FetchError, match=re.escape("--out must be a folder") + "$"):
        fetch.check_out(path)


def test_out_outside_the_repo_is_accepted(tmp_path: Path) -> None:
    assert (
        fetch.check_out(tmp_path / "new" / "deeper")
        == (tmp_path / "new" / "deeper").resolve()
    )
    assert fetch.check_out(tmp_path) == tmp_path.resolve()


def test_write_postings_writes_one_json_line_each(tmp_path: Path) -> None:
    rows: list[dict[str, object]] = [
        {"id": "a", "title": "é"},
        {"id": "b", "title": "x"},
    ]
    path = fetch.write_postings(tmp_path / "deep" / "out", rows)
    assert path.name == "postings.jsonl"
    lines = path.read_text(encoding="utf-8").split("\n")
    assert [json.loads(line) for line in lines[:-1]] == rows
    assert lines[-1] == ""
    assert "é" in path.read_text(encoding="utf-8")


class Reply:
    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = headers
        self.body = body
        self.asked: list[int] = []

    def __enter__(self) -> "Reply":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self, count: int) -> bytes:
        self.asked.append(count)
        return self.body[:count]


class Opener:
    def __init__(self, result: object) -> None:
        self.result = result
        self.requests: list[urllib.request.Request] = []
        self.timeouts: list[float] = []

    def open(self, request: urllib.request.Request, timeout: float) -> object:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_urllib_fetcher_sends_the_headers_and_lowercases_reply_headers() -> None:
    reply = Reply(200, {"Retry-After": "3", "X-RateLimit-Remaining": "1"}, b"[]")
    opener = Opener(reply)
    got = fetch.urllib_fetcher(
        "https://api.lever.co/x", {"User-Agent": "tool", "Accept": "a"}, opener
    )
    assert got == Response(
        200, {"retry-after": "3", "x-ratelimit-remaining": "1"}, b"[]"
    )
    request = opener.requests[0]
    assert request.full_url == "https://api.lever.co/x"
    assert request.get_header("User-agent") == "tool"
    assert opener.timeouts == [config.REQUEST_TIMEOUT]
    assert reply.asked == [config.MAX_BODY_BYTES + 1]


def test_urllib_fetcher_refuses_a_body_over_the_cap() -> None:
    reply = Reply(200, {}, b"x" * (config.MAX_BODY_BYTES + 5))
    with pytest.raises(FetchError, match=re.escape("reply is larger than") + ".*$"):
        fetch.urllib_fetcher("https://api.lever.co/x", {}, Opener(reply))


def test_urllib_fetcher_accepts_a_body_of_exactly_the_cap() -> None:
    reply = Reply(200, {}, b"x" * config.MAX_BODY_BYTES)
    got = fetch.urllib_fetcher("https://api.lever.co/x", {}, Opener(reply))
    assert len(got.body) == config.MAX_BODY_BYTES


def test_urllib_fetcher_closes_the_http_error() -> None:
    closed: list[bool] = []

    class Closing(urllib.error.HTTPError):
        def close(self) -> None:
            closed.append(True)

    error = Closing("https://api.lever.co/x", 500, "no", Message(), None)
    fetch.urllib_fetcher("https://api.lever.co/x", {}, Opener(error))
    assert closed == [True]


def test_urllib_fetcher_turns_http_errors_into_responses() -> None:
    headers = Message()
    headers["Retry-After"] = "4"
    error = urllib.error.HTTPError("https://api.lever.co/x", 429, "no", headers, None)
    got = fetch.urllib_fetcher("https://api.lever.co/x", {}, Opener(error))
    assert got == Response(429, {"retry-after": "4"}, b"")


def test_urllib_fetcher_turns_network_errors_into_clean_errors() -> None:
    problems = (
        urllib.error.URLError("x"),
        TimeoutError("x"),
        OSError("x"),
        http.client.IncompleteRead(b"x"),
        http.client.BadStatusLine("x"),
    )
    for problem in problems:
        with pytest.raises(FetchError, match=re.escape("request failed") + "$"):
            fetch.urllib_fetcher("https://api.lever.co/x", {}, Opener(problem))


def test_the_real_opener_ignores_proxy_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    plain = urllib.request.build_opener()
    assert any(isinstance(h, urllib.request.ProxyHandler) for h in plain.handlers)
    opener = fetch.make_opener()
    assert not any(isinstance(h, urllib.request.ProxyHandler) for h in opener.handlers)


def test_the_real_opener_does_not_follow_redirects() -> None:
    request = urllib.request.Request("https://api.lever.co/x")
    found = fetch.NoRedirect().redirect_request(
        request, None, 301, "moved", Message(), "https://example.com/"
    )
    assert found is None
    assert any(isinstance(h, fetch.NoRedirect) for h in fetch.make_opener().handlers)


def run_fetch(
    out: Path, fake: Fake, clock: Clock, source: str = "greenhouse", *extra: str
) -> int:
    argv = ["fetch", "--source", source, "--board", "example-board"]
    argv += ["--company", COMPANIES[0], *extra, "--out", str(out)]
    return cli.main(argv, fetcher=fake, throttle=clock.throttle())


def test_fetch_command_writes_postings_and_the_pipeline_reads_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    fake = Fake(clock, [ok(fixture_text("greenhouse"))])
    fetched = tmp_path / "fetched"
    assert run_fetch(fetched, fake, clock) == 0
    assert capsys.readouterr().out == "postings written: 2\n"
    assert [p.name for p in fetched.iterdir()] == ["postings.jsonl"]
    code = cli.main(
        ["run", "--in", str(fetched), "--out", str(tmp_path / "exported")]
        + ["--as-of", "2026-06-30", "--extract", "regex"]
    )
    assert code == 0
    assert capsys.readouterr().out.startswith(
        "postings read: 2\nexported: 2\nfailed: 0\n"
    )


def test_fetch_without_out_fails(capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["fetch", "--source", "lever", "--board", "example-board"]
    with pytest.raises(SystemExit) as stop:
        cli.main(argv + ["--company", COMPANIES[0]])
    assert stop.value.code == 2
    assert "the following arguments are required: --out" in capsys.readouterr().err


def test_fetch_command_refuses_a_repo_path_before_any_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    fake = Fake(clock, [])
    assert run_fetch(REPO / "fetch-out-test", fake, clock) == 1
    assert capsys.readouterr().err == "error: --out must be outside the repo\n"
    link = tmp_path / "link"
    link.symlink_to(REPO / "docs")
    assert run_fetch(link / "sub", fake, clock) == 1
    assert capsys.readouterr().err == "error: --out must be outside the repo\n"
    assert fake.urls == []
    assert not (REPO / "fetch-out-test").exists()
    assert not (REPO / "docs" / "sub").exists()


def test_fetch_command_reports_a_bad_reply_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    broken = json.loads(fixture_text("greenhouse"))
    del broken["jobs"][1]["title"]
    fake = Fake(clock, [ok(json.dumps(broken))])
    out = tmp_path / "out"
    assert run_fetch(out, fake, clock) == 1
    assert capsys.readouterr().err == "error: greenhouse job 2: missing field title\n"
    assert not out.exists()


def test_fetch_command_reports_a_write_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    fake = Fake(clock, [ok(fixture_text("greenhouse"))])
    out = tmp_path / "out"
    out.mkdir()
    (out / "postings.jsonl").mkdir()
    assert run_fetch(out, fake, clock) == 1
    assert capsys.readouterr().err.startswith("error: cannot write the output: ")


def test_fetch_command_rejects_an_unknown_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    with pytest.raises(SystemExit) as stop:
        run_fetch(tmp_path / "o", Fake(clock, []), clock, "workday")
    assert stop.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_fetch_command_refuses_a_fixture_only_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "LIVE_ALLOWED", {"greenhouse": False})
    clock = Clock()
    fake = Fake(clock, [])
    assert run_fetch(tmp_path / "o", fake, clock) == 1
    err = capsys.readouterr().err
    assert err == "error: greenhouse is fixture-only, live fetch refused\n"
    assert fake.urls == []


@given(
    st.lists(
        st.tuples(
            st.floats(min_value=0, max_value=5),
            st.one_of(st.none(), st.floats(min_value=0, max_value=500)),
        ),
        min_size=2,
        max_size=30,
    )
)
def test_requests_are_never_closer_than_the_gap(
    steps: list[tuple[float, float | None]],
) -> None:
    clock = Clock()
    throttle = clock.throttle()
    times = []
    for pause, hold in steps:
        clock.now += pause
        throttle.wait()
        times.append(clock.now)
        if hold is not None:
            throttle.hold(hold)
    assert all(g >= config.MIN_REQUEST_GAP - 1e-9 for g in gap(times))


def test_blank_company_is_refused_before_any_request() -> None:
    for company in ("", " ", "\t\n  "):
        clock = Clock()
        fake = Fake(clock, [])
        with pytest.raises(FetchError, match=re.escape("company is empty") + "$"):
            fetch.fetch_postings(
                "greenhouse", "example-board", company, fake, clock.throttle()
            )
        assert fake.urls == []


def make_git_folder(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path.resolve()


def test_git_root_is_the_top_folder_of_the_current_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_git_folder(tmp_path / "other")
    (root / "sub").mkdir()
    monkeypatch.chdir(root / "sub")
    found = fetch.git_root()
    assert found is not None
    assert found.resolve() == root


def test_git_root_is_none_when_git_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert fetch.git_root() is None

    def broken(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(fetch.subprocess, "run", broken)
    assert fetch.git_root() is None


def test_out_inside_the_git_root_of_the_cwd_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_git_folder(tmp_path / "other")
    monkeypatch.chdir(root)
    message = "--out must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(root / "data")
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(root)
    assert fetch.check_out(tmp_path / "elsewhere") == (tmp_path / "elsewhere").resolve()


def test_without_git_the_built_in_repo_root_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetch, "git_root", lambda: None)
    assert fetch.repo_roots() == [REPO.resolve()]
    with pytest.raises(FetchError, match=re.escape("--out must be outside the repo")):
        fetch.check_out(REPO / "docs")
    assert fetch.check_out(tmp_path) == tmp_path.resolve()


def test_repo_that_is_itself_a_symlink_is_followed(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    message = "--out must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(real / "data", link)
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(link / "data", link)
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(link, real)
    assert fetch.check_out(tmp_path / "other", link) == (tmp_path / "other").resolve()


def case_variant(path: Path) -> Path:
    name = path.name
    swapped = name.swapcase()
    assert swapped != name
    return path.with_name(swapped)


def test_a_case_variant_of_the_repo_path_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    variant = case_variant(repo)
    message = "--out must be outside the repo"
    if not variant.exists():
        pytest.skip("case-sensitive filesystem, the symlink alias test covers this")
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(variant / "data", repo)
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(variant, repo)


def test_a_hard_alias_of_the_repo_is_refused_by_samefile(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "sub").mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(repo)
    message = "--out must be outside the repo"
    for target in (alias / "sub" / "new" / "deeper", alias / "sub", alias):
        with pytest.raises(FetchError, match=re.escape(message) + "$"):
            fetch.check_out(target, repo)
    assert not (repo / "sub" / "new").exists()


def test_inside_uses_the_same_folder_not_the_spelling(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(repo)
    assert fetch.inside(alias / "missing" / "deeper", repo)
    assert fetch.inside(alias, repo)
    other = tmp_path / "other"
    other.mkdir()
    assert not fetch.inside(other / "missing", repo)
    assert not fetch.inside(other, tmp_path / "does-not-exist")


def test_the_link_target_is_checked_against_every_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    (out / fetch.OUT_NAME).symlink_to(second / "stolen.jsonl")
    monkeypatch.setattr(fetch, "repo_roots", lambda: [first, second])
    message = f"{fetch.OUT_NAME} must be outside the repo"
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(out)
    assert not (second / "stolen.jsonl").exists()
    monkeypatch.setattr(fetch, "repo_roots", lambda: [second, first])
    with pytest.raises(FetchError, match=re.escape(message) + "$"):
        fetch.check_out(out)


def test_repo_roots_resolves_a_symlinked_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    monkeypatch.setattr(fetch, "REPO_ROOT", link)
    monkeypatch.setattr(fetch, "git_root", lambda: link)
    assert fetch.repo_roots() == [real.resolve(), real.resolve()]


def test_git_root_is_none_on_a_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired("git", 10)

    monkeypatch.setattr(fetch.subprocess, "run", slow)
    assert fetch.git_root() is None


def test_git_root_is_none_when_git_prints_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def quiet(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["git"], 0, stdout="\n", stderr="")

    monkeypatch.setattr(fetch.subprocess, "run", quiet)
    assert fetch.git_root() is None


DATE = "Wed, 21 Oct 2015 07:28:00 GMT"
DATE_EPOCH = 1445412480.0


def dated_pull(header: str, wall: float) -> list[float]:
    clock = Clock()
    fake = Fake(clock, [Response(429, {"retry-after": header}, b""), ok("[]")])
    throttle = Throttle(clock.read, clock.sleep, lambda: wall)
    fetch.fetch_postings("lever", "example-board", COMPANIES[0], fake, throttle)
    return gap(fake.times)


def test_retry_after_as_an_http_date_is_waited() -> None:
    assert dated_pull(DATE, DATE_EPOCH - 30) == [30.0]
    assert dated_pull("Wed, 21 Oct 2015 07:28:00 -0000", DATE_EPOCH - 12) == [12.0]


def test_an_http_date_above_the_cap_stops_without_a_retry() -> None:
    assert dated_pull(DATE, DATE_EPOCH - 60) == [60.0]
    with pytest.raises(FetchError, match="^" + re.escape(LONG_WAIT) + "$"):
        dated_pull(DATE, DATE_EPOCH - 61)


def test_a_past_http_date_waits_only_the_request_gap() -> None:
    assert dated_pull(DATE, DATE_EPOCH + 500) == [config.MIN_REQUEST_GAP]


def test_wait_seconds_reads_both_forms() -> None:
    assert fetch.wait_seconds("7", 0.0) == 7.0
    assert fetch.wait_seconds("0", 0.0) == 0.0
    assert fetch.wait_seconds(DATE, DATE_EPOCH - 5) == 5.0
    assert fetch.wait_seconds(DATE, DATE_EPOCH + 5) == 0.0
    assert fetch.wait_seconds("999999999", 0.0) == 999999999.0
    assert fetch.wait_seconds("1234567890", 0.0) == float("inf")
    assert fetch.wait_seconds("0000000007", 0.0) == 7.0
    for bad in ("", "soon", "-3", "7.5", "1 Jan 99999999999 00:00:00 GMT"):
        assert fetch.wait_seconds(bad, 0.0) is None


@given(st.text(max_size=60))
def test_wait_seconds_never_raises(text: str) -> None:
    found = fetch.wait_seconds(text, 1_700_000_000.0)
    assert found is None or found >= 0.0


def test_throttle_reads_the_wall_clock_by_default() -> None:
    assert 1_700_000_000 < Throttle().wall() < 4_000_000_000
