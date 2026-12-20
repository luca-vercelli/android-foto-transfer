import json
import sqlite3
from pathlib import Path


DEFAULTS = {
    "host": "",
    "port": "22",
    "user": "",
    "dest": str(Path.home() / "AndroidPhotos"),
    "remote_dirs": "",
    "mode": "sync",
    "ls_path": "/",
    "delete": False,
    "paranoid": False,
    "verbose": False,
}


class Settings:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        self.db.commit()

    def load(self):
        self.db.executemany(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            ((key, json.dumps(value)) for key, value in DEFAULTS.items()),
        )
        self.db.commit()
        values = dict(DEFAULTS)
        rows = self.db.execute("SELECT key, value FROM settings").fetchall()
        for key, value in rows:
            if key in values:
                values[key] = json.loads(value)
        return values

    def save(self, key: str, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )
        self.db.commit()

    def close(self):
        self.db.close()