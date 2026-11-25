import argparse
import sys
from datetime import date
from pathlib import Path

from postings_pipeline import pipeline
from postings_pipeline.export import write_export
from postings_pipeline.load import LoadError, load_as_of, load_labels, load_postings
from postings_pipeline.report import write_report


def run_command(source: Path, out: Path, as_of: date | None) -> int:
    if source.resolve() == out.resolve():
        print("error: --out must be a different folder than --in", file=sys.stderr)
        return 1
    try:
        postings = load_postings(source)
        labels = load_labels(source)
        day = as_of or load_as_of(source)
    except LoadError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    result = pipeline.run(postings, labels, day)
    write_export(out, result.records)
    write_report(out, result.report)
    failed = result.report["failed"]
    assert isinstance(failed, list)
    print(f"postings read: {len(postings)}")
    print(f"exported: {len(result.records)}")
    print(f"failed: {len(failed)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="postings-pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="clean, dedup and export a postings folder")
    run.add_argument("--in", dest="source", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--as-of", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    return run_command(args.source, args.out, args.as_of)


if __name__ == "__main__":
    sys.exit(main())
