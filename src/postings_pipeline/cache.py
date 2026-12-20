import hashlib
import json
import sqlite3
from pathlib import Path

from postings_pipeline.load import LoadError, plain
from postings_pipeline.outcome import Outcome, done, failed
from postings_pipeline.reply import check_fields

TABLE = (
    "CREATE TABLE IF NOT EXISTS outcomes (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
)


def cache_key(model: str, version: str, text: str) -> str:
    packed = json.dumps([model, version, text], ensure_ascii=True)
    return hashlib.sha256(packed.encode("ascii")).hexdigest()


def check_inside(path: Path, folder: Path) -> Path:
    try:
        # A new cache can be absent. An existing link must resolve fully.
        inside = path.resolve(strict=path.is_symlink()).parent == folder.resolve()
    except (OSError, RuntimeError):
        inside = False
    if not inside:
        raise LoadError(f"{plain(path.name)}: cache file is outside its folder")
    return path


def cache_file(folder: Path, model: str) -> Path:
    digest = hashlib.sha256(model.encode("utf-8", "surrogatepass")).hexdigest()
    return check_inside(folder / f"cache-{digest}.sqlite", folder)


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
    def __init__(self, path: Path | str, folder: Path | None = None) -> None:
        self.path = str(path)
        self.folder = folder
        self.db: sqlite3.Connection | None = None

    def bad(self) -> LoadError:
        return LoadError(f"{plain(Path(self.path).name)}: not a usable cache file")

    def open(self) -> sqlite3.Connection:
        if self.db is None:
            if self.folder is not None:
                check_inside(Path(self.path), self.folder)
            if Path(self.path).is_symlink():
                name = plain(Path(self.path).name)
                raise LoadError(f"{name}: cache file is a symlink")
            try:
                if self.path != ":memory:":
                    Path(self.path).parent.mkdir(parents=True, exist_ok=True)
                self.db = sqlite3.connect(self.path)
                self.db.execute("PRAGMA journal_mode=WAL")
                self.db.execute("PRAGMA synchronous=NORMAL")
                self.db.execute(TABLE)
                self.db.commit()
            except (OSError, sqlite3.Error):
                self.close()
                raise self.bad() from None
        return self.db

    def get(self, key: str) -> Outcome | None:
        if self.db is None and self.path != ":memory:":
            if not Path(self.path).exists():
                return None
        try:
            sql = "SELECT value FROM outcomes WHERE key = ?"
            row = self.open().execute(sql, (key,)).fetchone()
        except sqlite3.Error:
            raise self.bad() from None
        if row is None:
            return None
        return unpack(str(row[0]))

    def put(self, key: str, outcome: Outcome) -> None:
        db = self.open()
        try:
            sql = "INSERT OR REPLACE INTO outcomes (key, value) VALUES (?, ?)"
            db.execute(sql, (key, pack(outcome)))
            db.commit()
        except sqlite3.Error:
            raise self.bad() from None

    def close(self) -> None:
        if self.db is not None:
            self.db.close()
            self.db = None
