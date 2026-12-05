import http.client
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import IO

from postings_pipeline import config
from postings_pipeline.adapters import READERS, SOURCES
from postings_pipeline.load import LoadError, parse, short

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_NAME = "postings.jsonl"
BOARD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
WAIT_SECONDS = re.compile(r"[0-9]+")
WAIT_DIGITS = 9
URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json&skip={skip}&limit={limit}",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}",
}


class FetchError(LoadError):
    pass


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


Fetcher = Callable[[str, dict[str, str]], Response]


class Throttle:
    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.clock = clock
        self.sleep = sleep
        self.wall = wall
        self.last: float | None = None
        self.not_before = 0.0
        self.too_long = False

    def wait(self) -> None:
        due = self.not_before
        if self.last is not None:
            due = max(due, self.last + config.MIN_REQUEST_GAP)
        now = self.clock()
        if due > now:
            self.sleep(due - now)
        self.last = self.clock()

    def hold(self, seconds: float) -> None:
        if seconds > config.MAX_WAIT:
            self.too_long = True
        until = self.clock() + min(seconds, config.MAX_WAIT)
        self.not_before = max(self.not_before, until)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


def make_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def urllib_fetcher(
    url: str,
    headers: dict[str, str],
    opener: urllib.request.OpenerDirector | None = None,
) -> Response:
    request = urllib.request.Request(url, headers=headers, method="GET")
    use = opener or make_opener()
    try:
        with use.open(request, timeout=config.REQUEST_TIMEOUT) as reply:
            body = reply.read(config.MAX_BODY_BYTES + 1)
            status = reply.status
            found = {k.lower(): v for k, v in reply.headers.items()}
    except urllib.error.HTTPError as error:
        found = {k.lower(): v for k, v in error.headers.items()}
        error.close()
        return Response(error.code, found, b"")
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        raise FetchError("request failed") from None
    if len(body) > config.MAX_BODY_BYTES:
        raise FetchError(f"reply is larger than {config.MAX_BODY_BYTES} bytes")
    return Response(status, found, body)


def wait_seconds(after: str, now: float) -> float | None:
    if WAIT_SECONDS.fullmatch(after):
        return float(after) if len(after.lstrip("0")) <= WAIT_DIGITS else math.inf
    try:
        when = parsedate_to_datetime(after)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0.0, when.timestamp() - now)
    except (TypeError, ValueError, IndexError, OverflowError, OSError):
        return None


def hold_for(reply: Response, throttle: Throttle) -> None:
    after = wait_seconds(reply.headers.get("retry-after", ""), throttle.wall())
    if after is not None:
        throttle.hold(after)
    elif reply.status == 429 or reply.headers.get("x-ratelimit-remaining") == "0":
        throttle.hold(config.MAX_WAIT)


def get_body(url: str, source: str, fetcher: Fetcher, throttle: Throttle) -> str:
    headers = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}
    for _ in range(config.MAX_TRIES):
        if throttle.too_long:
            raise FetchError(
                f"{source}: Retry-After asks for more than {config.MAX_WAIT:.0f} "
                "seconds, fetch stopped"
            )
        throttle.wait()
        reply = fetcher(url, headers)
        hold_for(reply, throttle)
        if reply.status == 429:
            continue
        if reply.status != 200:
            raise FetchError(f"{source}: status {reply.status}")
        try:
            return reply.body.decode("utf-8")
        except UnicodeDecodeError:
            raise FetchError(f"{source}: reply is not UTF-8") from None
    raise FetchError(f"{source}: rate limited after {config.MAX_TRIES} tries")


def parse_body(text: str, source: str) -> object:
    try:
        return parse(text, source)
    except LoadError as error:
        raise FetchError(str(error)) from None


def lever_pages(board: str, fetcher: Fetcher, throttle: Throttle) -> list[object]:
    items: list[object] = []
    for page in range(config.MAX_PAGES):
        skip = page * config.PAGE_SIZE
        url = URLS["lever"].format(board=board, skip=skip, limit=config.PAGE_SIZE)
        data = parse_body(get_body(url, "lever", fetcher, throttle), "lever")
        if not isinstance(data, list):
            raise FetchError("lever: top level is not a list")
        items.extend(data)
        if len(data) < config.PAGE_SIZE:
            return items
    raise FetchError(f"lever: more than {config.MAX_PAGES} pages")


def fetch_postings(
    source: str, board: str, company: str, fetcher: Fetcher, throttle: Throttle
) -> list[dict[str, object]]:
    if source not in SOURCES:
        raise FetchError(f"unknown source {short(source[:40])}")
    if not config.LIVE_ALLOWED.get(source, False):
        raise FetchError(f"{source} is fixture-only, live fetch refused")
    if not BOARD.fullmatch(board):
        raise FetchError("board token is not valid")
    if not company.strip():
        raise FetchError("company is empty")
    data: object
    if source == "lever":
        data = lever_pages(board, fetcher, throttle)
    else:
        url = URLS[source].format(board=board)
        data = parse_body(get_body(url, source, fetcher, throttle), source)
    return READERS[source](data, company)


def inside(path: Path, repo: Path) -> bool:
    if path == repo or repo in path.parents:
        return True
    for part in (path, *path.parents):
        try:
            if os.path.samefile(part, repo):
                return True
        except OSError:
            continue
    return False


def git_root() -> Path | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = done.stdout.strip()
    if done.returncode != 0 or not line:
        return None
    return Path(line)


def repo_roots() -> list[Path]:
    roots = [REPO_ROOT]
    found = git_root()
    if found is not None:
        roots.append(found)
    return [root.resolve() for root in roots]


def check_out(out: Path, repo: Path | None = None) -> Path:
    roots = [repo.resolve()] if repo is not None else repo_roots()
    found = out.resolve()
    if any(inside(found, root) for root in roots):
        raise FetchError("--out must be outside the repo")
    if found.exists() and not found.is_dir():
        raise FetchError("--out must be a folder")
    if any(inside((found / OUT_NAME).resolve(), root) for root in roots):
        raise FetchError(f"{OUT_NAME} must be outside the repo")
    return found


def write_postings(out: Path, rows: list[dict[str, object]]) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / OUT_NAME
    lines = [json.dumps(row, ensure_ascii=False) + "\n" for row in rows]
    path.write_text("".join(lines), encoding="utf-8", newline="\n")
    return path
