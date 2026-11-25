import hashlib
import json
import sqlite3
from pathlib import Path

from postings_pipeline.outcome import Outcome, done, failed
from postings_pipeline.reply import check_fields

TABLE = (
    "CREATE TABLE IF NOT EXISTS outcomes (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
)


def cache_key(model: str, version: str, text: str) -> str:
    packed = json.dumps([model, version, text], ensure_ascii=True)
    return hashlib.sha256(packed.encode("ascii")).hexdigest()


def pack(outcome: Outcome) -> str:
    if outcome.fields is None:
        return json.dumps({"failed": outcome.reason})
    return json.dumps({"fields": outcome.fields})


def unpack(value: str) -> Outcome | None:
    try:
        data = json.loads(value)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    reason = data.get("failed")
    if isinstance(reason, str) and len(data) == 1:
        return failed(reason)
    fields = data.get("fields")
    if isinstance(fields, dict) and len(data) == 1 and not check_fields(fields):
        return done(fields)
    return None


class Cache:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(str(path))
        self.db.execute(TABLE)
        self.db.commit()

    def get(self, key: str) -> Outcome | None:
        row = self.db.execute(
            "SELECT value FROM outcomes WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        return unpack(str(row[0]))

    def put(self, key: str, outcome: Outcome) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO outcomes (key, value) VALUES (?, ?)",
            (key, pack(outcome)),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()
