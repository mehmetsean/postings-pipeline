import argparse
import sys
import time
from datetime import date
from pathlib import Path

from postings_pipeline import fetch, pipeline
from postings_pipeline.adapters import SOURCES
from postings_pipeline.cache import Cache
from postings_pipeline.export import BULK_NAME, STATIC_NAME, write_export
from postings_pipeline.extract import Extractor, regex_outcome
from postings_pipeline.fetch import Fetcher, Throttle
from postings_pipeline.load import (
    LoadError,
    load_as_of,
    load_labels,
    load_postings,
    os_message,
    plain,
    short,
)
from postings_pipeline.notice import NOTICE_NAME
from postings_pipeline.provider import ProviderError
from postings_pipeline.replay import ReplayProvider, load_replies, models_in
from postings_pipeline.report import REPORT_NAME, write_report
from postings_pipeline.state import STATE_NAME, compare, load_state, save_state

REGEX = "regex"
CACHE_NAME = "cache.sqlite"


def build_extractor(
    name: str, replies: Path | None, cache_path: Path
) -> tuple[pipeline.Extract, Extractor | None]:
    if name == REGEX:
        return regex_outcome, None
    if replies is None:
        raise LoadError(f"--extract {short(name)} needs --replies FILE")
    saved = load_replies(replies)
    if name not in models_in(saved):
        raise LoadError(
            f"{plain(replies.name)}: no saved replies for model {short(name)}"
        )
    extractor = Extractor(ReplayProvider(name, saved), name, Cache(cache_path))
    return extractor.extract, extractor


def path_error(source: Path, out: Path, state: Path, cache: Path | None) -> str:
    taken = [BULK_NAME, STATIC_NAME, REPORT_NAME, NOTICE_NAME]
    exports = {(out / name).resolve() for name in taken}
    pairs = [("--state", state)] + ([("--cache", cache)] if cache else [])
    for label, path in pairs:
        found = path.resolve()
        if found.is_dir() or (found.parent.exists() and not found.parent.is_dir()):
            return f"{label} must be a file path"
        if source.resolve() in found.parents:
            return f"{label} must be outside --in"
        if found in exports:
            return f"{label} must not be an export or report file of --out"
    if cache is not None and cache.resolve() == state.resolve():
        return "--state and --cache must be different files"
    return ""


def run_command(args: argparse.Namespace) -> int:
    source, out, name = args.source, args.out, args.extract
    if source.resolve() == out.resolve():
        print("error: --out must be a different folder than --in", file=sys.stderr)
        return 1
    if name is None and (args.replies or args.cache or args.state):
        print("error: --replies, --cache and --state need --extract", file=sys.stderr)
        return 1
    if name == REGEX and (args.replies or args.cache):
        print("error: --replies and --cache need a model name", file=sys.stderr)
        return 1
    started = time.perf_counter()
    state_path = args.state or out / STATE_NAME
    if name is not None:
        cache_arg = None if name == REGEX else args.cache or out / CACHE_NAME
        wrong = path_error(source, out, state_path, cache_arg)
        if wrong:
            print(f"error: {wrong}", file=sys.stderr)
            return 1
    extractor = None
    try:
        postings = load_postings(source)
        labels = load_labels(source) if name is None else {}
        day = args.as_of or load_as_of(source)
        extract = None
        old: dict[str, str] = {}
        if name is not None:
            old = load_state(state_path)
            cache_path = args.cache or out / CACHE_NAME
            extract, extractor = build_extractor(name, args.replies, cache_path)
        result = pipeline.run(postings, labels, day, extract=extract)
    except (LoadError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        if extractor is not None and extractor.cache is not None:
            extractor.cache.close()
    try:
        write_export(out, result.records)
        write_report(out, result.report)
        if name is not None:
            save_state(state_path, result.hashes)
    except OSError as error:
        print(
            f"error: cannot write the output: {os_message(error)}",
            file=sys.stderr,
        )
        return 1
    if not postings:
        print("warning: postings.jsonl has no postings", file=sys.stderr)
    failed = result.report["failed"]
    assert isinstance(failed, list)
    print(f"postings read: {len(postings)}")
    print(f"exported: {len(result.records)}")
    print(f"failed: {len(failed)}")
    if name is not None:
        print_counters(name, extractor, compare(old, result.hashes), started)
    return 0


def print_counters(
    name: str, extractor: Extractor | None, changes: dict[str, int], started: float
) -> None:
    print(f"extractor: {short(name)}")
    print(f"model calls: {extractor.model_calls if extractor else 0}")
    print(f"cache hits: {extractor.cache_hits if extractor else 0}")
    for key in ("new", "changed", "unchanged", "removed"):
        print(f"{key} since last run: {changes[key]}")
    print(f"seconds: {time.perf_counter() - started:.2f}")


def fetch_command(
    args: argparse.Namespace, fetcher: Fetcher | None, throttle: Throttle | None
) -> int:
    try:
        out = fetch.check_out(args.out)
        rows = fetch.fetch_postings(
            args.source,
            args.board,
            args.company,
            fetcher or fetch.urllib_fetcher,
            throttle or Throttle(),
        )
        fetch.write_postings(out, rows)
    except LoadError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"error: cannot write the output: {os_message(error)}",
            file=sys.stderr,
        )
        return 1
    print(f"postings written: {len(rows)}")
    return 0


def main(
    argv: list[str] | None = None,
    fetcher: Fetcher | None = None,
    throttle: Throttle | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="postings-pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="clean, dedup and export a postings folder")
    run.add_argument("--in", dest="source", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--as-of", type=date.fromisoformat, default=None)
    run.add_argument("--extract", default=None, help="regex or a model name")
    run.add_argument("--replies", type=Path, default=None)
    run.add_argument("--cache", type=Path, default=None)
    run.add_argument("--state", type=Path, default=None)
    pull = commands.add_parser("fetch", help="download postings from a job board")
    pull.add_argument("--source", choices=SOURCES, required=True)
    pull.add_argument("--board", required=True)
    pull.add_argument("--company", required=True)
    pull.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return fetch_command(args, fetcher, throttle)
    return run_command(args)


if __name__ == "__main__":
    sys.exit(main())
