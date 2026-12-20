import sqlite3
from pathlib import Path


def open_db(dest: Path) -> sqlite3.Connection:
    db = sqlite3.connect(dest / "transfer_log.sqlite")
    db.execute(
        """CREATE TABLE IF NOT EXISTS transferred (
            remote_path TEXT, size INTEGER, mtime INTEGER,
            sha256 TEXT, dest_path TEXT, deleted INTEGER DEFAULT 0,
            PRIMARY KEY (remote_path, size, mtime))"""
    )
    return db