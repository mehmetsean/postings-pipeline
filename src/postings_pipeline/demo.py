import argparse
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from html import escape
from pathlib import Path

from postings_pipeline import generate, pipeline
from postings_pipeline.cache import Cache, cache_file
from postings_pipeline.config import DEDUP_THRESHOLD
from postings_pipeline.dedup import NEAR, classify, jaccard, shingles
from postings_pipeline.evaluate import (
    Prediction,
    Scores,
    load_texts,
    replay_extractors,
    run_method,
    score,
    show,
)
from postings_pipeline.extract import Extractor, regex_outcome
from postings_pipeline.load import (
    LoadError,
    load_as_of,
    load_families,
    load_labels,
    load_postings,
    os_message,
    plain,
    read_text,
)
from postings_pipeline.normalize import normalize
from postings_pipeline.notice import NOTICE_NAME, NOTICE_TEXT, write_notice
from postings_pipeline.outcome import Outcome
from postings_pipeline.provider import ProviderError
from postings_pipeline.replay import ReplayProvider, load_replies, models_in
from postings_pipeline.schema import LABEL_FIELDS

ROOT = Path(__file__).resolve().parents[2]
PAGE_NAME = "index.html"
SHINGLE_ROWS = 12
TABLE_TITLES = ("Dedup, normalize and regex", "Model replay")
DISCLAIMER = (
    "Learning and portfolio software, provided as is. It is not a hiring, legal "
    "or employment advice tool, and it gives no guarantee about the accuracy of "
    "any extracted field or duplicate decision. Extraction output can be wrong "
    "and must not be used to judge a person or a company. All demo postings are "
    "synthetic."
)


class DemoError(ValueError):
    pass


@dataclass(frozen=True)
class RunRow:
    name: str
    read: int
    kept: int
    exact: int
    near: int
    repost: int
    stale: int
    exported: int
    failed: int


@dataclass(frozen=True)
class NearPair:
    kept_id: str
    other_id: str
    company: str
    kept_title: str
    other_title: str
    score: float
    shared: list[str]
    union: int


@dataclass(frozen=True)
class Table:
    title: str
    header: list[str]
    rows: list[list[str]]


@dataclass(frozen=True)
class Data:
    as_of: str
    total: int
    extractors: list[str]
    runs: list[RunRow]
    scores: dict[str, dict[str, Scores]]
    pair: NearPair | None
    tables: list[Table]


def read_table(text: str, title: str) -> Table:
    lines = text.split("\n")
    heading = f"### {title}"
    if heading not in lines:
        raise DemoError(f"benchmark.md: no section {title}")
    rows: list[list[str]] = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif rows:
            break
    rows = [r for r in rows if not all(set(c) <= {"-", " "} for c in r)]
    if len(rows) < 2:
        raise DemoError(f"benchmark.md: no table in section {title}")
    return Table(title, rows[0], rows[1:])


def find_pair(postings: list[dict[str, object]], as_of_day: date) -> NearPair | None:
    cleaned = [normalize(p) for p in postings]
    by_id = {c.id: c for c in cleaned}
    decisions = classify(cleaned, as_of_day)
    for ident in sorted(decisions):
        decision = decisions[ident]
        if decision.outcome != NEAR:
            continue
        kept, other = by_id[decision.kept], by_id[ident]
        a, b = shingles(kept.text), shingles(other.text)
        value = jaccard(a, b)
        if value < DEDUP_THRESHOLD:
            continue
        shared = sorted(" ".join(s) for s in a & b)
        return NearPair(
            kept.id,
            other.id,
            kept.company,
            kept.title,
            other.title,
            value,
            shared,
            len(a | b),
        )
    return None


def run_row(name: str, result: pipeline.Result, total: int) -> RunRow:
    counts = result.report["counts"]
    failed = result.report["failed"]
    assert isinstance(counts, dict) and isinstance(failed, list)
    return RunRow(
        name,
        total,
        counts["kept"],
        counts["exact_duplicate"],
        counts["near_duplicate"],
        counts["repost"],
        counts["stale_among_kept"],
        len(result.records),
        len(failed),
    )


def fields_of(extract: Callable[[str], Outcome]) -> Callable[[str], Prediction]:
    def call(text: str) -> Prediction:
        return extract(text).fields

    return call


def collect(folder: Path, replies: Path, benchmark: Path) -> Data:
    text = read_text(benchmark)
    postings = load_postings(folder)
    as_of = load_as_of(folder)
    texts = load_texts(folder)
    labels = load_labels(folder)
    families = load_families(folder)
    ids = list(texts)
    names = models_in(load_replies(replies))
    runs: list[RunRow] = []
    scores: dict[str, dict[str, Scores]] = {}
    for name in ["regex", *names]:
        cache = None
        fresh: Callable[[str], Outcome] = regex_outcome
        extract: Callable[[str], Outcome] = regex_outcome
        if name != "regex":
            cache = Cache(cache_file(folder, name), folder)
            fresh = replay_extractors(replies, [name])[name].extract
            provider = ReplayProvider(name, load_replies(replies))
            extract = Extractor(provider, name, cache).extract
        try:
            result = pipeline.run(postings, {}, as_of, extract=extract)
        finally:
            if cache is not None:
                cache.close()
        runs.append(run_row(name, result, len(postings)))
        guesses = run_method(fields_of(fresh), texts)
        scores[name] = {
            fam: score(guesses, labels, [i for i in ids if families[i] == fam])
            for fam in ("A", "H")
        }
    tables = [read_table(text, title) for title in TABLE_TITLES]
    return Data(
        as_of=as_of.isoformat(),
        total=len(postings),
        extractors=["regex", *names],
        runs=runs,
        scores=scores,
        pair=find_pair(postings, as_of),
        tables=tables,
    )


CSS = """
:root{--bg:#fff;--text:#1a1a1a;--muted:#4a4a4a;--line:#c9d1d9;--head:#eef2f6;
--accent:#0b4f8a;--note:#fff8e1;--gap:1rem;--radius:6px;--font:system-ui,
-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,Menlo,Consolas,
monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:1rem/1.5 var(--font)}
main,header,footer{max-width:62rem;margin:0 auto;padding:var(--gap)}
h1{font-size:1.6rem;margin:0 0 .5rem}
h2{font-size:1.25rem;margin:2rem 0 .5rem;border-bottom:1px solid var(--line)}
h3{font-size:1.05rem;margin:1.25rem 0 .25rem}
p,li{max-width:46rem}
a{color:var(--accent)}
a:focus-visible,.wrap:focus-visible,.skip:focus{outline:3px solid var(--accent);
outline-offset:2px}
.skip{position:absolute;left:-999px;top:0;background:var(--bg);padding:.5rem}
.skip:focus{left:var(--gap)}
.note{background:var(--note);border:1px solid var(--line);border-radius:var(--radius);
padding:.5rem .75rem}
.wrap{margin-bottom:1rem;overflow-x:auto;border:1px solid var(--line);
border-radius:var(--radius)}
table{border-collapse:collapse;width:100%;font-size:.9rem}
caption{text-align:left;padding:.5rem;font-weight:600}
th,td{padding:.35rem .6rem;border-top:1px solid var(--line);text-align:right;
white-space:nowrap}
th:first-child,td:first-child{text-align:left}
thead th{background:var(--head)}
tbody th{font-weight:400}
code,.mono{font-family:var(--mono);font-size:.85rem}
.pair{display:grid;gap:var(--gap);grid-template-columns:repeat(auto-fit,
minmax(16rem,1fr))}
.card{border:1px solid var(--line);border-radius:var(--radius);padding:.5rem .75rem}
.flow{max-width:22rem;width:100%;height:auto}
.flow text{font:13px var(--font);fill:var(--text)}
.flow rect{fill:var(--head);stroke:var(--accent);stroke-width:1.5}
.flow path{stroke:var(--accent);stroke-width:1.5;fill:none}
.flow .tip{fill:var(--accent)}
footer{border-top:1px solid var(--line);margin-top:2rem;color:var(--muted);
font-size:.9rem}
"""

STEPS = (
    "postings.jsonl (raw text)",
    "clean and normalize",
    "dedup: exact, near, repost, stale",
    "extract fields (regex or saved reply)",
    "validate against the schema",
    "bulk.ndjson, postings.json, report.json",
)


def flow_svg() -> str:
    parts = [
        '<svg class="flow" role="img" aria-labelledby="flow-t flow-d" '
        'viewBox="0 0 320 400">',
        '<title id="flow-t">Pipeline steps</title>',
        '<desc id="flow-d">Six boxes top to bottom: '
        + escape("; ".join(STEPS))
        + ".</desc>",
    ]
    for i, step in enumerate(STEPS):
        top = 8 + i * 65
        parts.append(f'<rect x="10" y="{top}" width="300" height="42" rx="6"/>')
        parts.append(f'<text x="160" y="{top + 26}" text-anchor="middle">')
        parts.append(f"{escape(step)}</text>")
        if i < len(STEPS) - 1:
            mid = top + 42
            parts.append(f'<path d="M160 {mid} V{mid + 23}"/>')
            parts.append(
                f'<path class="tip" d="M154 {mid + 17} L160 {mid + 23} '
                f'L166 {mid + 17} Z"/>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def cell(tag: str, text: str, scope: str = "", span: int = 0) -> str:
    extra = (f' scope="{scope}"' if scope else "") + (
        f' colspan="{span}"' if span else ""
    )
    return f"<{tag}{extra}>{escape(text)}</{tag}>"


def wrap(caption: str, head: list[str], body: list[str], label: str) -> str:
    return (
        f'<div class="wrap" role="region" aria-label="{escape(label)}" tabindex="0">'
        f"<table><caption>{escape(caption)}</caption>"
        f"<thead>{''.join(head)}</thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def run_table(data: Data) -> str:
    names = ["Read", "Kept", "Exact duplicate", "Near duplicate", "Repost"]
    names += ["Stale among kept", "Exported", "Failed"]
    head = [
        "<tr>"
        + cell("th", "Extractor", "col")
        + "".join(cell("th", n, "col") for n in names)
        + "</tr>"
    ]
    body = []
    for r in data.runs:
        values = [r.read, r.kept, r.exact, r.near, r.repost, r.stale, r.exported]
        values.append(r.failed)
        body.append(
            "<tr>"
            + cell("th", r.name, "row")
            + "".join(cell("td", f"{v:,}") for v in values)
            + "</tr>"
        )
    caption = f"Outcomes for {data.total} postings, as of {data.as_of}"
    return wrap(caption, head, body, "Run report table")


def score_table(data: Data, family: str) -> str:
    top = ["<tr><td></td>"]
    for name in data.extractors:
        top.append(cell("th", name, "colgroup", 2))
    top.append("</tr>")
    sub = ["<tr>" + cell("th", "Field", "col")]
    for _ in data.extractors:
        sub.append(cell("th", "Precision", "col"))
        sub.append(cell("th", "Recall", "col"))
    sub.append("</tr>")
    body = []
    for key in LABEL_FIELDS:
        row = [cell("th", key, "row")]
        for name in data.extractors:
            counts = data.scores[name][family].fields[key]
            row.append(cell("td", show(counts.precision())))
            row.append(cell("td", show(counts.recall())))
        body.append("<tr>" + "".join(row) + "</tr>")
    caption = f"Family {family}: precision and recall per field"
    return wrap(caption, ["".join(top), "".join(sub)], body, f"Family {family} table")


def bench_table(table: Table) -> str:
    head = ["<tr>" + "".join(cell("th", h, "col") for h in table.header) + "</tr>"]
    body = []
    for row in table.rows:
        first = cell("th", row[0], "row")
        rest = "".join(cell("td", c) for c in row[1:])
        body.append(f"<tr>{first}{rest}</tr>")
    return wrap(table.title, head, body, f"{table.title} table")


def pair_section(pair: NearPair | None) -> str:
    if pair is None:
        return "<p>No near duplicate pair was found in this run.</p>"
    cards = "".join(
        f'<div class="card"><h3>{escape(who)}</h3>'
        f'<p><span class="mono">{escape(ident)}</span><br>{escape(title)}</p></div>'
        for who, ident, title in (
            ("Kept posting", pair.kept_id, pair.kept_title),
            ("Dropped as near duplicate", pair.other_id, pair.other_title),
        )
    )
    shown = pair.shared[:SHINGLE_ROWS]
    items = "".join(f'<li class="mono">{escape(s)}</li>' for s in shown)
    more = len(pair.shared) - len(shown)
    tail = f"<p>and {more} more shared shingles.</p>" if more > 0 else ""
    return (
        f"<p>Company: {escape(pair.company)}. The two postings share "
        f"{len(pair.shared)} of {pair.union} three word shingles, a Jaccard score "
        f"of {pair.score:.3f} (threshold {DEDUP_THRESHOLD}).</p>"
        f'<div class="pair">{cards}</div>'
        f"<h3>Shared shingles</h3><ul>{items}</ul>{tail}"
    )


def render(data: Data) -> str:
    notice = NOTICE_TEXT.splitlines()[1]
    tables = "".join(bench_table(t) for t in data.tables)
    body = f"""<a class="skip" href="#main">Skip to content</a>
<header>
<h1>postings-pipeline demo</h1>
<p class="note">All postings on this page are synthetic data from a seeded
generator (seed {generate.EVAL_SEED}, {data.total} postings). Nothing here is a
real job posting.</p>
</header>
<main id="main">
<h2 id="flow">How a posting moves</h2>
{flow_svg()}
<h2 id="run">Run report</h2>
<p>The same {data.total} postings go through the pipeline three times: with the
regex baseline and with the saved replies of two local models. Kept postings
that fail extraction or the schema are listed as failed.</p>
{run_table(data)}
<h2 id="accuracy">Precision and recall per field</h2>
<p>Family A is the template family the regex baseline was written against.
Family H is a held-out family it never saw. A ratio with nothing to divide shows
n/a.</p>
<h3>Family A</h3>
{score_table(data, "A")}
<h3>Family H</h3>
{score_table(data, "H")}
<h2 id="pair">One near duplicate pair</h2>
{pair_section(data.pair)}
<h2 id="bench">Benchmark</h2>
<p>Copied from docs/benchmark.md. Measured on one Apple M4 Mac; model rows
replay saved replies and do not time a live model.</p>
{tables}
</main>
<footer>
<p>{escape(notice)}</p>
<p>{escape(DISCLAIMER)}</p>
</footer>"""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>postings-pipeline demo (synthetic data)</title>\n"
        f"<style>{CSS}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n"
    )


def write_demo(out: Path, data: Data) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / PAGE_NAME).write_text(render(data), encoding="utf-8", newline="\n")
    write_notice(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="postings_pipeline.demo")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "demo")
    parser.add_argument("--work", type=Path, default=None)
    parser.add_argument("--replies", type=Path, default=ROOT / "data" / "replies.jsonl")
    parser.add_argument(
        "--benchmark", type=Path, default=ROOT / "docs" / "benchmark.md"
    )
    args = parser.parse_args(argv)
    try:
        if args.work is None:
            with tempfile.TemporaryDirectory() as temp:
                return build(Path(temp), args)
        return build(args.work, args)
    except (LoadError, DemoError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot write the output: {os_message(error)}", file=sys.stderr)
        return 1


def build(work: Path, args: argparse.Namespace) -> int:
    generate.write_dataset(work, generate.EVAL_SEED, generate.EVAL_SIZE)
    data = collect(work, args.replies, args.benchmark)
    write_demo(args.out, data)
    page = plain(str(args.out / PAGE_NAME))
    print(f"wrote {page} and {plain(str(args.out / NOTICE_NAME))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
