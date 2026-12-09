import argparse
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from postings_pipeline.baseline import regex_extract
from postings_pipeline.extract import Extractor
from postings_pipeline.load import (
    LoadError,
    load_families,
    load_labels,
    load_postings,
    plain,
    short,
)
from postings_pipeline.normalize import clean_text
from postings_pipeline.provider import ProviderError
from postings_pipeline.replay import ReplayProvider, load_replies, models_in
from postings_pipeline.schema import LABEL_FIELDS

SCALARS = tuple(key for key in LABEL_FIELDS if key != "skills")
SALARY_FIELDS = ("salary_min", "salary_max")
MONEY = re.compile(r"[$€£]?\s*(\d{1,12}(?:,\d{3})*(?:\.\d+)?)\s*([kK]?)")

Prediction = dict[str, Any] | None


@dataclass(frozen=True)
class Counts:
    total: int = 0
    exact: int = 0
    predicted: int = 0
    labeled: int = 0
    correct: int = 0

    def precision(self) -> float | None:
        return ratio(self.correct, self.predicted)

    def recall(self) -> float | None:
        return ratio(self.correct, self.labeled)

    def exact_rate(self) -> float | None:
        return ratio(self.exact, self.total)


@dataclass(frozen=True)
class Scores:
    fields: dict[str, Counts]
    total: int
    failed: int


def ratio(top: int, bottom: int) -> float | None:
    if bottom == 0:
        return None
    return top / bottom


def salary_value(value: object) -> object:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        match = MONEY.fullmatch(value.strip())
        if match:
            number = float(match.group(1).replace(",", ""))
            if match.group(2):
                number *= 1000
            if number == int(number):
                return int(number)
    return value


def clean_value(field: str, value: object) -> object:
    if field in SALARY_FIELDS:
        return salary_value(value)
    if isinstance(value, str):
        return clean_text(value).lower()
    return value


def skill_set(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {clean_text(s).lower() for s in value if isinstance(s, str) and s.strip()}


def add_scalar(counts: Counts, label: object, guess: object) -> Counts:
    same = label == guess
    return Counts(
        total=counts.total + 1,
        exact=counts.exact + (1 if same else 0),
        predicted=counts.predicted + (0 if guess is None else 1),
        labeled=counts.labeled + (0 if label is None else 1),
        correct=counts.correct + (1 if same and label is not None else 0),
    )


def add_skills(counts: Counts, label: set[str], guess: set[str]) -> Counts:
    return Counts(
        total=counts.total + 1,
        exact=counts.exact + (1 if label == guess else 0),
        predicted=counts.predicted + len(guess),
        labeled=counts.labeled + len(label),
        correct=counts.correct + len(label & guess),
    )


def score(
    predictions: dict[str, Prediction],
    labels: dict[str, dict[str, object]],
    ids: list[str],
) -> Scores:
    fields = {key: Counts() for key in LABEL_FIELDS}
    failed = 0
    for ident in ids:
        truth = labels[ident]
        guess = predictions.get(ident)
        if guess is None:
            failed += 1
            guess = {}
        for key in SCALARS:
            fields[key] = add_scalar(
                fields[key],
                clean_value(key, truth[key]),
                clean_value(key, guess.get(key)),
            )
        fields["skills"] = add_skills(
            fields["skills"], skill_set(truth["skills"]), skill_set(guess.get("skills"))
        )
    return Scores(fields, len(ids), failed)


def show(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def format_scores(title: str, scores: Scores) -> str:
    lines = [
        f"{title}: {scores.total} postings, {scores.failed} failed",
        f"{'field':<18}{'exact':>8}{'precision':>11}{'recall':>8}",
    ]
    for key in LABEL_FIELDS:
        counts = scores.fields[key]
        exact = "-" if key == "skills" else show(counts.exact_rate())
        lines.append(
            f"{key:<18}{exact:>8}{show(counts.precision()):>11}"
            f"{show(counts.recall()):>8}"
        )
    return "\n".join(lines)


def run_method(
    method: Callable[[str], Prediction], texts: dict[str, str]
) -> dict[str, Prediction]:
    return {ident: method(text) for ident, text in texts.items()}


def extractor_method(extractor: Extractor) -> Callable[[str], Prediction]:
    def call(text: str) -> Prediction:
        return extractor.extract(text).fields

    return call


def by_family(families: dict[str, str], ids: list[str], family: str) -> list[str]:
    return [ident for ident in ids if families[ident] == family]


def load_texts(folder: Path) -> dict[str, str]:
    found = {
        str(p["id"]): clean_text(str(p["description"])) for p in load_postings(folder)
    }
    return {ident: found[ident] for ident in sorted(found)}


def replay_extractors(path: Path, chosen: list[str]) -> dict[str, Extractor]:
    saved = load_replies(path)
    have = models_in(saved)
    for name in chosen:
        if name not in have:
            raise LoadError(f"{plain(path.name)}: no replies for model {short(name)}")
    return {
        name: Extractor(ReplayProvider(name, saved), name) for name in chosen or have
    }


def evaluate(folder: Path, extractors: dict[str, Extractor] | None = None) -> str:
    texts = load_texts(folder)
    labels = load_labels(folder)
    families = load_families(folder)
    ids = list(texts)
    for ident in ids:
        if ident not in labels or ident not in families:
            raise LoadError(f"{short(ident)}: missing from labels.jsonl or plan.json")
    methods: dict[str, Callable[[str], Prediction]] = {"regex": regex_extract}
    for name, extractor in (extractors or {}).items():
        methods[name] = extractor_method(extractor)
    blocks = []
    for name, method in methods.items():
        predictions = run_method(method, texts)
        for family in ("A", "H"):
            chosen = by_family(families, ids, family)
            title = f"{name}, family {family}"
            blocks.append(format_scores(title, score(predictions, labels, chosen)))
    return "\n\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score extraction on a data folder.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--replies", type=Path, help="score saved model replies")
    parser.add_argument("--model", action="append", default=[], help="one model name")
    args = parser.parse_args(argv)
    if args.model and args.replies is None:
        parser.error("--model needs --replies")
    try:
        extractors = None
        if args.replies is not None:
            extractors = replay_extractors(args.replies, args.model)
        print(evaluate(args.folder, extractors))
    except (LoadError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0
