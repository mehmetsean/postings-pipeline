import argparse
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

from postings_pipeline import config, demo, generate
from postings_pipeline.evaluate import Scores, show
from postings_pipeline.load import LoadError, os_message, plain, read_raw, read_text
from postings_pipeline.provider import ProviderError
from postings_pipeline.scoring import run_scores

ROOT = Path(__file__).resolve().parents[2]
START = "<!-- numbers:start -->"
END = "<!-- numbers:end -->"
BENCH_NAME = "docs/benchmark.md"
NUMBER = re.compile(r"\d\.\d{3}")
COUNT = r"\d+"
SECONDS = r"\d+\.\d{3}"
RATE = r"\d{1,3}(?:,\d{3})*"
MACHINE_LINE = r"^Machine: \S.*, Python \d+\.\d+\.\d+$"
MACHINE_ROW = r"^\| Machine \| \S.* \|$"
SHOTS = ("demo-desktop", "demo-phone")
BENCH_ROWS = (
    "dedup, blocking plus Jaccard (sample)",
    "dedup, all pairs (sample)",
    "dedup, blocking plus Jaccard",
    "normalize and exact dedup, baseline loop",
    "normalize and exact dedup, pipeline",
    "extraction, regex baseline",
    "qwen3:8b, cache cold",
    "qwen3:8b, cache warm",
    "llama3.2:3b, cache cold",
    "llama3.2:3b, cache warm",
)


class ReproduceError(ValueError):
    pass


def default_scratch() -> Path | None:
    root = os.environ.get("TZ_SCRATCH")
    if not root:
        return None
    folder = Path(root) / "tmp"
    return folder if folder.is_dir() else None


def accuracy_rows(scores: dict[str, dict[str, Scores]]) -> list[str]:
    rows = []
    for name, families in scores.items():
        for family in ("A", "H"):
            fields = families[family].fields
            cells = [
                show(fields["remote_policy"].exact_rate()),
                show(fields["salary_min"].precision()),
                show(fields["salary_min"].recall()),
            ]
            rows.append(f"| {name} | {family} | " + " | ".join(cells) + " |")
    return rows


def build_block(replies: Path, benchmark: Path, scratch: Path | None) -> str:
    seed, size = generate.EVAL_SEED, generate.EVAL_SIZE
    with tempfile.TemporaryDirectory(dir=scratch) as temp:
        work = Path(temp)
        generate.write_dataset(work, seed, size)
        data = demo.collect(work, replies, benchmark)
    link = run_scores(generate.generate(seed, size), config.DEDUP_THRESHOLD)
    lines = [
        START,
        f"Seed {seed}, {size} synthetic postings, rebuilt by "
        "`python scripts/reproduce_readme.py --check`.",
        "",
        "| Extractor | Family | remote_policy exact | salary_min precision "
        "| salary_min recall |",
        "| --- | --- | --- | --- | --- |",
        *accuracy_rows(data.scores),
        "",
        f"- dedup precision {link.precision:.4f}",
        f"- dedup recall {link.recall:.4f}",
        f"- dedup recall without expected misses {link.recall_without_misses:.4f}",
        f"- predicted links {link.predicted}, planted links {link.planted}",
        END,
    ]
    return "\n".join(lines)


def read_block(text: str) -> str:
    if text.count(START) > 1 or text.count(END) > 1:
        raise ReproduceError("README has more than one numbers block")
    start = text.find(START)
    end = text.find(END)
    if start < 0 or end < start:
        raise ReproduceError("README has no numbers block")
    return text[start : end + len(END)]


def compare(readme: str, expected: str) -> list[str]:
    have = read_block(readme).splitlines()
    want = expected.splitlines()
    for number in range(max(len(have), len(want))):
        left = have[number] if number < len(have) else "(missing)"
        right = want[number] if number < len(want) else "(missing)"
        if left != right:
            return [
                f"numbers block differs at line {number + 1}: "
                f"README has {left!r}, rebuilt value is {right!r}"
            ]
    return []


def change_one_number(block: str) -> str:
    found = NUMBER.search(block)
    if found is None:
        raise ReproduceError("no number to change")
    last = found.end() - 1
    digit = (int(block[last]) + 1) % 10
    return block[:last] + str(digit) + block[last + 1 :]


def check_benchmark(text: str) -> list[str]:
    problems = []
    if not re.search(MACHINE_LINE, text, re.MULTILINE):
        problems.append(f"{BENCH_NAME}: no machine line")
    if not re.search(MACHINE_ROW, text, re.MULTILINE):
        problems.append(f"{BENCH_NAME}: no machine row")
    cells = [SECONDS] * 3
    tail = "".join(f" {cell} \\|" for cell in [COUNT, *cells, RATE, COUNT])
    for name in BENCH_ROWS:
        prefix = f"| {name} |"
        lines = [x for x in text.splitlines() if x.startswith(prefix)]
        if not lines:
            problems.append(f"{BENCH_NAME}: no row for {name}")
        elif not re.fullmatch(re.escape(prefix) + tail, lines[0]):
            problems.append(f"{BENCH_NAME}: bad row for {name}")
    return problems


def png_width(path: Path) -> int:
    head = read_raw(path)[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ReproduceError(f"{plain(path.name)}: no PNG header")
    return int(struct.unpack(">I", head[16:20])[0])


def one_value(text: str, pattern: str, name: str) -> str:
    found = re.search(pattern, text, re.MULTILINE)
    if found is None:
        raise ReproduceError(f"{name}: value not found")
    return found.group(1)


def expected_phrases(root: Path) -> list[str]:
    project = read_text(root / "pyproject.toml")
    floor = one_value(project, r"--cov-fail-under=(\d+)", "pyproject coverage floor")
    python = one_value(project, r'^requires-python = ">=(\d+\.\d+)"', "requires-python")
    widths = sorted(
        (png_width(root / "docs" / "screenshots" / f"{x}.png") for x in SHOTS),
        reverse=True,
    )
    bench = read_text(root / BENCH_NAME)
    sizes = [int(x) for x in re.findall(r"^\| [^|]+ \| (\d+) \|", bench, re.MULTILINE)]
    if config.MIN_REQUEST_GAP != 1.0:
        raise ReproduceError("request gap is not one second, reword the README")
    paging = config.PAGE_SIZE * config.MAX_PAGES
    seed, size = generate.EVAL_SEED, generate.EVAL_SIZE
    return [
        f"seed {seed} run of {size} postings",
        f"--seed {seed} --n {size}",
        f"coverage floor of {floor} percent",
        f"Only Python {python}",
        f"at {widths[0]} and {widths[1]} pixel widths",
        f"no {max(sizes):,} posting run",
        f"{paging:,} postings or more",
        "at most one request per second",
    ]


def check_claims(readme: str, root: Path = ROOT) -> list[str]:
    problems = []
    for phrase in expected_phrases(root):
        if phrase not in readme:
            problems.append(f"README does not contain {phrase!r}")
    return problems


def run_check(args: argparse.Namespace) -> int:
    scratch = args.scratch or default_scratch()
    readme = read_text(args.readme)
    expected = build_block(args.replies, args.benchmark, scratch)
    problems = compare(readme, expected)
    bench = read_text(args.benchmark)
    problems += check_benchmark(bench)
    problems += check_claims(readme)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    broken = readme.replace(
        read_block(readme), change_one_number(read_block(readme)), 1
    )
    if not compare(broken, expected):
        print("error: a changed number was not caught", file=sys.stderr)
        return 1
    print("negative case: check failed as expected on a changed number")
    print("OK: README numbers match the rebuilt numbers")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reproduce_readme")
    parser.add_argument("--check", action="store_true", help="compare with README")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    parser.add_argument("--replies", type=Path, default=ROOT / "data" / "replies.jsonl")
    parser.add_argument("--benchmark", type=Path, default=ROOT / BENCH_NAME)
    parser.add_argument("--scratch", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        needed = [args.replies, args.benchmark]
        for path in [args.readme, *needed] if args.check else needed:
            if not path.exists():
                shown = plain(str(path))
                raise ReproduceError(
                    f"{shown} not found, run from a repo checkout or pass the path"
                )
        if args.check:
            return run_check(args)
        scratch = args.scratch or default_scratch()
        print(build_block(args.replies, args.benchmark, scratch))
    except (ReproduceError, LoadError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"error: cannot write the scratch folder: {os_message(error)}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
