import argparse
import sys
import time
from datetime import date
from pathlib import Path

from postings_pipeline import pipeline
from postings_pipeline.cache import Cache
from postings_pipeline.export import write_export
from postings_pipeline.extract import Extractor, regex_outcome
from postings_pipeline.load import LoadError, load_as_of, load_labels, load_postings
from postings_pipeline.provider import ProviderError
from postings_pipeline.replay import ReplayProvider, load_replies, models_in
from postings_pipeline.report import write_report
from postings_pipeline.state import STATE_NAME, compare, load_state, save_state

REGEX = "regex"
CACHE_NAME = "cache.sqlite"


def build_extractor(
    name: str, replies: Path | None, cache_path: Path
) -> tuple[pipeline.Extract, Extractor | None]:
    if name == REGEX:
        return regex_outcome, None
    if replies is None:
        raise LoadError(f"--extract {name} needs --replies FILE")
    saved = load_replies(replies)
    if name not in models_in(saved):
        raise LoadError(f"{replies.name}: no saved replies for model {name}")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    extractor = Extractor(ReplayProvider(name, saved), name, Cache(cache_path))
    return extractor.extract, extractor


def run_command(args: argparse.Namespace) -> int:
    source, out, name = args.source, args.out, args.extract
    if source.resolve() == out.resolve():
        print("error: --out must be a different folder than --in", file=sys.stderr)
        return 1
    if name is None and (args.replies or args.cache or args.state):
        print("error: --replies, --cache and --state need --extract", file=sys.stderr)
        return 1
    started = time.perf_counter()
    state_path = args.state or out / STATE_NAME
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
    write_export(out, result.records)
    write_report(out, result.report)
    failed = result.report["failed"]
    assert isinstance(failed, list)
    print(f"postings read: {len(postings)}")
    print(f"exported: {len(result.records)}")
    print(f"failed: {len(failed)}")
    if name is not None:
        save_state(state_path, result.hashes)
        print_counters(name, extractor, compare(old, result.hashes), started)
    return 0


def print_counters(
    name: str, extractor: Extractor | None, changes: dict[str, int], started: float
) -> None:
    print(f"extractor: {name}")
    print(f"model calls: {extractor.model_calls if extractor else 0}")
    print(f"cache hits: {extractor.cache_hits if extractor else 0}")
    for key in ("new", "changed", "unchanged", "removed"):
        print(f"{key} since last run: {changes[key]}")
    print(f"seconds: {time.perf_counter() - started:.2f}")


def main(argv: list[str] | None = None) -> int:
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
    args = parser.parse_args(argv)
    return run_command(args)


if __name__ == "__main__":
    sys.exit(main())
