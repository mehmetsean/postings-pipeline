import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from postings_pipeline.extract import MAX_ATTEMPTS, Extractor
from postings_pipeline.load import LoadError, plain, read_lines, short
from postings_pipeline.notice import write_notice
from postings_pipeline.prompt import PROMPT_VERSION
from postings_pipeline.provider import Provider, ProviderError

REPLIES_NAME = "replies.jsonl"
FIELDS = ("model", "prompt_version", "posting_id", "attempt", "prompt_sha256", "reply")
TEXT_FIELDS = ("model", "prompt_version", "posting_id")
SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SavedReply:
    model: str
    prompt_version: str
    posting_id: str
    attempt: int
    prompt_sha256: str
    reply: str


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def check_row(row: dict[str, object], where: str) -> SavedReply:
    extra = sorted(set(row) - set(FIELDS))
    if extra:
        raise LoadError(f"{where}: unknown key {short(extra[0])}")
    for key in TEXT_FIELDS:
        value = row[key]
        if not isinstance(value, str) or not value.strip():
            raise LoadError(f"{where}: {key} is not non-empty text")
    attempt = row["attempt"]
    if isinstance(attempt, bool) or not isinstance(attempt, int):
        raise LoadError(f"{where}: attempt is not a whole number")
    if not 1 <= attempt <= MAX_ATTEMPTS:
        raise LoadError(f"{where}: attempt is not from 1 to {MAX_ATTEMPTS}")
    sha, reply = row["prompt_sha256"], row["reply"]
    if not isinstance(sha, str) or SHA256.fullmatch(sha) is None:
        raise LoadError(f"{where}: prompt_sha256 is not 64 lowercase hex digits")
    if not isinstance(reply, str):
        raise LoadError(f"{where}: reply is not text")
    return SavedReply(
        str(row["model"]),
        str(row["prompt_version"]),
        str(row["posting_id"]),
        attempt,
        sha,
        reply,
    )


def load_replies(path: Path) -> list[SavedReply]:
    rows = read_lines(path, FIELDS)
    return [
        check_row(row, f"{plain(path.name)}: line {number}")
        for number, row in enumerate(rows, start=1)
    ]


def models_in(saved: list[SavedReply]) -> list[str]:
    return sorted({item.model for item in saved})


class ReplayProvider:
    def __init__(self, model: str, saved: list[SavedReply]) -> None:
        self.model = model
        self.replies: dict[str, list[str]] = {}
        for item in saved:
            if item.model == model:
                self.replies.setdefault(item.prompt_sha256, []).append(item.reply)
        self.calls: dict[str, int] = {}

    def complete(self, prompt: str) -> str:
        key = prompt_hash(prompt)
        number = self.calls.get(key, 0) + 1
        self.calls[key] = number
        stored = self.replies.get(key, [])
        if number > len(stored):
            raise ProviderError(
                f"no saved reply for model {short(self.model)}, prompt "
                f"{key[:12]}, call {number} (saved: {len(stored)})"
            )
        return stored[number - 1]


class Recorder:
    def __init__(self, inner: Provider, model: str, prompt_version: str) -> None:
        self.inner = inner
        self.model = model
        self.prompt_version = prompt_version
        self.saved: list[SavedReply] = []
        self.posting_id = ""
        self.attempt = 0

    def start(self, posting_id: str) -> None:
        self.posting_id = posting_id
        self.attempt = 0

    def complete(self, prompt: str) -> str:
        if not self.posting_id:
            raise ProviderError("recorder has no posting: call start first")
        if self.attempt >= MAX_ATTEMPTS:
            raise ProviderError(f"more than {MAX_ATTEMPTS} attempts for one posting")
        reply = self.inner.complete(prompt)
        self.attempt += 1
        self.saved.append(
            SavedReply(
                self.model,
                self.prompt_version,
                self.posting_id,
                self.attempt,
                prompt_hash(prompt),
                reply,
            )
        )
        return reply


def line_for(item: SavedReply) -> str:
    row = {key: getattr(item, key) for key in FIELDS}
    return json.dumps(row, ensure_ascii=True) + "\n"


def write_replies(folder: Path, saved: list[SavedReply]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / REPLIES_NAME
    temp = folder / (REPLIES_NAME + ".tmp")
    text = "".join(line_for(item) for item in saved)
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)
    write_notice(folder)
    return path


def record_model(
    inner: Provider, model: str, texts: dict[str, str], version: str = PROMPT_VERSION
) -> list[SavedReply]:
    recorder = Recorder(inner, model, version)
    extractor = Extractor(recorder, model, version=version)
    for ident in sorted(texts):
        recorder.start(ident)
        extractor.extract(texts[ident])
    return recorder.saved
