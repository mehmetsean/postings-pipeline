"""Benchmark: dedup, normalize, regex and model replay rates."""

import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from postings_pipeline.baseline import regex_extract
from postings_pipeline.cache import Cache, cache_file
from postings_pipeline.config import DEDUP_THRESHOLD
from postings_pipeline.dedup import Groups, digest, jaccard, link_groups, shingles
from postings_pipeline.extract import Extractor
from postings_pipeline.generate import (
    EVAL_SEED,
    EVAL_SIZE,
    MIN_POSTINGS,
    GenerationError,
    write_dataset,
)
from postings_pipeline.load import LoadError, load_postings, os_message, short
from postings_pipeline.normalize import Normalized, normalize
from postings_pipeline.provider import ProviderError
from postings_pipeline.replay import ReplayProvider, load_replies

ROOT = Path(__file__).resolve().parents[1]
REPLIES = ROOT / "data" / "replies.jsonl"
MODELS = ("qwen3:8b", "llama3.2:3b")
BIG_SEED = 7
SAMPLE_SEED = 8
MAX_POSTINGS = 1_000_000
MAX_SAMPLE = 50_000
SAMPLE = 5_000
MODEL_SAMPLE = 200


class BenchError(RuntimeError):
    pass


def peak_mb(raw: int, system: str) -> float:
    if system == "Darwin":
        return raw / 1024 / 1024
    if system == "Linux":
        return raw / 1024
    raise BenchError(f"ru_maxrss unit is not known for {system}")


def refused(path: Path, repo: Path, temps: list[Path]) -> bool:
    found = path.resolve()
    for bad in [repo, *temps]:
        if found == bad.resolve() or bad.resolve() in found.parents:
            return True
    return False


TEMPS = ["/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp"]
TEMPS += ["/var/folders", "/private/var/folders"]


def check_scratch(path: Path, label: str = "--scratch") -> Path:
    temps = [Path(tempfile.gettempdir())] + [Path(t) for t in TEMPS]
    if refused(path, ROOT, temps):
        raise BenchError(f"{label} must be outside the repo and the temp folder")
    return path


def groups_of(ordered: list[Normalized], groups: Groups) -> list[list[Normalized]]:
    members: dict[str, list[Normalized]] = defaultdict(list)
    for posting in ordered:
        members[groups.find(posting.id)].append(posting)
    return list(members.values())


def all_pairs(postings: list[Normalized]) -> list[list[Normalized]]:
    ordered = sorted(postings, key=lambda p: p.id)
    sets = [shingles(p.text) for p in ordered]
    hashes = [digest(p) for p in ordered]
    groups = Groups([p.id for p in ordered])
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            same = hashes[i] == hashes[j] and ordered[i].text == ordered[j].text
            if same or jaccard(sets[i], sets[j]) >= DEDUP_THRESHOLD:
                groups.join(ordered[i].id, ordered[j].id)
    return groups_of(ordered, groups)


def exact_pairs(found: list[list[Normalized]]) -> list[list[str]]:
    pairs = []
    for group in found:
        by_hash: dict[str, list[str]] = defaultdict(list)
        for posting in group:
            by_hash[digest(posting)].append(posting.id)
        for ids in by_hash.values():
            pairs += [[a, b] for i, a in enumerate(ids) for b in ids[i + 1 :]]
    return sorted(pairs)


def sha_of(value: object) -> str:
    text = json.dumps(value, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dedup_job(folder: Path, method: str) -> dict[str, Any]:
    cleaned = [normalize(p) for p in load_postings(folder)]
    start = time.perf_counter()
    found = link_groups(cleaned) if method == "blocked" else all_pairs(cleaned)
    seconds = time.perf_counter() - start
    pairs = exact_pairs(found)
    blocks: dict[str, int] = defaultdict(int)
    for posting in cleaned:
        blocks[posting.block] += 1
    return {
        "n": len(cleaned),
        "seconds": seconds,
        "exact_sha": sha_of(pairs),
        "exact_pairs": len(pairs),
        "linked": len(cleaned) - len(found),
        "largest_block": max(blocks.values()),
        "blocks": len(blocks),
    }


def groups_sha(groups: dict[str, list[str]]) -> tuple[str, int]:
    found = sorted(sorted(ids) for ids in groups.values() if len(ids) > 1)
    return sha_of(found), sum(len(ids) for ids in found)


def baseline_loop(rows: list[dict[str, object]]) -> dict[str, list[str]]:
    seen: dict[str, list[str]] = {}
    for row in rows:
        text = f"{row['company']}\n{row['title']}\n{row['description']}"
        key = hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()
        seen.setdefault(key, []).append(str(row["id"]))
    return seen


def pipeline_loop(rows: list[dict[str, object]]) -> dict[str, list[str]]:
    seen: dict[str, list[str]] = {}
    for row in rows:
        clean = normalize(row)
        seen.setdefault(digest(clean), []).append(clean.id)
    return seen


def normalize_job(folder: Path, method: str) -> dict[str, Any]:
    rows = load_postings(folder)
    start = time.perf_counter()
    groups = baseline_loop(rows) if method == "baseline" else pipeline_loop(rows)
    seconds = time.perf_counter() - start
    exact_sha, duplicates = groups_sha(groups)
    return {
        "n": len(rows),
        "seconds": seconds,
        "exact_sha": exact_sha,
        "exact_pairs": duplicates,
    }


def regex_job(folder: Path) -> dict[str, Any]:
    texts = [str(p["description"]) for p in load_postings(folder)]
    start = time.perf_counter()
    found = [regex_extract(text) for text in texts]
    seconds = time.perf_counter() - start
    return {"n": len(found), "seconds": seconds}


def model_job(folder: Path, model: str, cache: Path, sample: int) -> dict[str, Any]:
    texts = [str(p["description"]) for p in load_postings(folder)][:sample]
    provider = ReplayProvider(model, load_replies(REPLIES))
    extractor = Extractor(provider, model, Cache(cache, cache.parent))
    start = time.perf_counter()
    outcomes = [extractor.extract(text) for text in texts]
    seconds = time.perf_counter() - start
    return {
        "n": len(texts),
        "seconds": seconds,
        "model_calls": extractor.model_calls,
        "cache_hits": extractor.cache_hits,
        "failed": sum(1 for o in outcomes if o.failed),
    }


def check_count(value: int, label: str, low: int, high: int) -> int:
    if not low <= value <= high:
        raise BenchError(f"{label} must be from {low:,} to {high:,}")
    return value


def check_model(args: argparse.Namespace) -> None:
    if args.model is None:
        raise BenchError("--model NAME is needed")
    if args.cache is None:
        raise BenchError("--cache FILE is needed")
    if args.model not in MODELS:
        raise BenchError(f"--model must be one of {', '.join(MODELS)}")
    if args.sample is None:
        args.sample = MODEL_SAMPLE
    check_count(args.sample, "--sample", 1, EVAL_SIZE)


def child(args: argparse.Namespace) -> int:
    job = args.job
    if args.folder is None:
        raise BenchError("--folder DIR is needed")
    folder = check_scratch(args.folder, "--folder")
    if args.cache is not None:
        check_scratch(args.cache, "--cache")
    if job == "model":
        check_model(args)
    if job.startswith("dedup-"):
        result = dedup_job(folder, job.removeprefix("dedup-"))
    elif job.startswith("normalize-"):
        result = normalize_job(folder, job.removeprefix("normalize-"))
    elif job == "regex":
        result = regex_job(folder)
    elif job == "model":
        result = model_job(folder, args.model, args.cache, args.sample)
    else:
        raise BenchError(f"unknown job {short(job)}")
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result["peak_mb"] = peak_mb(raw, platform.system())
    print(json.dumps(result))
    return 0


def launch(job: str, folder: Path, *extra: str) -> dict[str, Any]:
    command = [sys.executable, str(Path(__file__).resolve()), "--job", job]
    command += ["--folder", str(folder), *extra]
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as error:
        raise BenchError(f"job {job} cannot start: {os_message(error)}") from None
    if done.returncode != 0:
        tail = short(done.stderr.strip(), 300, last=True)
        raise BenchError(f"job {job} failed: {tail}")
    lines = done.stdout.strip().splitlines()
    try:
        result = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise BenchError(f"job {job} printed no JSON result") from None
    if not isinstance(result, dict):
        raise BenchError(f"job {job} printed no JSON result")
    return result


def check_exact(first: dict[str, Any], second: dict[str, Any], what: str) -> None:
    if first["exact_sha"] != second["exact_sha"]:
        raise BenchError(
            f"exact duplicate sets differ for {what} "
            f"({first['exact_pairs']} against {second['exact_pairs']}): "
            "no timing is printed"
        )


def row(name: str, result: dict[str, Any], per_minute: bool = False) -> str:
    rate = result["n"] / result["seconds"] * (60 if per_minute else 1)
    cells = [name, str(result["n"]), f"{result['seconds']:.3f}"]
    cells += [f"{rate:,.0f}", f"{result['peak_mb']:.0f}"]
    return "| " + " | ".join(cells) + " |"


def cpu_name() -> str:
    if platform.system() == "Darwin":
        try:
            done = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            done = None
        if done is not None and done.stdout.strip():
            return done.stdout.strip()
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def machine_line() -> str:
    if platform.system() == "Darwin":
        system = f"macOS {platform.mac_ver()[0]}"
    else:
        system = f"{platform.system()} {platform.release()}"
    ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    return (
        f"Machine: {system}, {cpu_name()}, {ram:.0f} GB RAM, "
        f"Python {platform.python_version()}"
    )


def build_data(base: Path, n: int, sample: int) -> dict[str, Path]:
    found = {
        "big": base / f"n{n}",
        "sample": base / f"n{sample}",
        "eval": base / "eval",
    }
    write_dataset(found["big"], BIG_SEED, n, repeat=True)
    write_dataset(found["sample"], SAMPLE_SEED, sample, repeat=True)
    write_dataset(found["eval"], EVAL_SEED, EVAL_SIZE)
    return found


def run_all(base: Path, n: int, sample: int, model_sample: int) -> str:
    base.mkdir(parents=True, exist_ok=True)
    data = build_data(base, n, sample)
    cache_dir = Path(tempfile.mkdtemp(prefix="cache-", dir=base))
    blocked = launch("dedup-blocked", data["sample"])
    pairs = launch("dedup-pairs", data["sample"])
    check_exact(blocked, pairs, "blocked and all pairs dedup")
    base_loop = launch("normalize-baseline", data["big"])
    pipe_loop = launch("normalize-pipeline", data["big"])
    check_exact(base_loop, pipe_loop, "the baseline loop and the pipeline")
    big = launch("dedup-blocked", data["big"])
    regex = launch("regex", data["big"])
    models = {}
    for model in MODELS:
        cache = cache_file(cache_dir, model)
        options = ["--model", model, "--cache", str(cache), "--sample"]
        options.append(str(model_sample))
        cold = launch("model", data["eval"], *options)
        warm = launch("model", data["eval"], *options)
        models[model] = (cold, warm)
    return report(n, sample, blocked, pairs, base_loop, pipe_loop, big, regex, models)


def report(
    n: int,
    sample: int,
    blocked: dict[str, Any],
    pairs: dict[str, Any],
    base_loop: dict[str, Any],
    pipe_loop: dict[str, Any],
    big: dict[str, Any],
    regex: dict[str, Any],
    models: dict[str, tuple[dict[str, Any], dict[str, Any]]],
) -> str:
    out = [machine_line()]
    out.append(f"Data: {n} postings in repeat mode, a {sample} posting sample")
    out.append(
        f"Exact duplicate check: passed. Sample: {pairs['exact_pairs']} exact pairs "
        f"in both methods. Normalize: {base_loop['exact_pairs']} postings in "
        "exact duplicate sets in both loops."
    )
    average = big["n"] / big["blocks"]
    out.append(
        f"Block size b at {n} postings: largest {big['largest_block']}, "
        f"average {average:.2f} ({big['blocks']} blocks)"
    )
    out.append(
        "Near duplicate gap on the sample, postings joined to an earlier posting: "
        f"blocking {blocked['linked']}, all pairs {pairs['linked']}"
    )
    out.append("")
    out.append("| Method | Postings | Seconds | Postings per second | Peak MB |")
    out.append("| --- | --- | --- | --- | --- |")
    out.append(row("dedup, blocking plus Jaccard (sample)", blocked))
    out.append(row("dedup, all pairs (sample)", pairs))
    out.append(row("dedup, blocking plus Jaccard", big))
    out.append(row("normalize and exact dedup, baseline loop", base_loop))
    out.append(row("normalize and exact dedup, pipeline", pipe_loop))
    out.append(row("extraction, regex baseline", regex))
    out.append("")
    out.append("| Model replay | Postings | Seconds | Postings per minute | Peak MB |")
    out.append("| --- | --- | --- | --- | --- |")
    for model, (cold, warm) in models.items():
        out.append(row(f"{model}, cache cold", cold, per_minute=True))
        out.append(row(f"{model}, cache warm", warm, per_minute=True))
    out.append("")
    for model, (cold, warm) in models.items():
        out.append(
            f"{model}: cold {cold['model_calls']} model calls, "
            f"{cold['cache_hits']} cache hits, {cold['failed']} failed; "
            f"warm {warm['model_calls']} model calls, {warm['cache_hits']} cache hits"
        )
    out.append("Note: the baseline loop does less work than the pipeline.")
    out.append("It has no NFKC, no HTML strip and no company or location rules.")
    out.append("Model rows replay saved replies: they time the pipeline and the")
    out.append("cache, not a live model. Peak MB includes loading the data.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the benchmark.")
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--n", type=int, default=100_000)
    parser.add_argument("--sample", type=int, default=None)
    parser.add_argument("--model-sample", type=int, default=MODEL_SAMPLE)
    parser.add_argument("--job")
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.job:
            return child(args)
        if args.scratch is None:
            raise BenchError("--scratch DIR is needed")
        check_count(args.n, "--n", MIN_POSTINGS, MAX_POSTINGS)
        if args.sample is None:
            args.sample = SAMPLE
        check_count(args.sample, "--sample", MIN_POSTINGS, MAX_SAMPLE)
        if args.sample >= args.n:
            raise BenchError("--sample must be smaller than --n")
        check_count(args.model_sample, "--model-sample", 1, EVAL_SIZE)
        base = check_scratch(args.scratch) / "postings-pipeline-bench"
        print(run_all(base, args.n, args.sample, args.model_sample))
    except (BenchError, GenerationError, LoadError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot write the output: {os_message(error)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
