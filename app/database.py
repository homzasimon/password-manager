import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .utils import VaultError


@contextmanager
def transaction(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    if not path.is_file():
        raise VaultError(
            "Vault does not exist. Create it with init or restore a backup."
        )
    connection = None
    try:
        connection = sqlite3.connect(
            path.resolve().as_uri() + "?mode=rw",
            uri=True,
            timeout=15,
            isolation_level=None,
        )
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except sqlite3.Error:
        raise VaultError(
            "Cannot access the vault database. Check its format, permissions, free space and other running operations."
        ) from None
    finally:
        if connection is not None:
            connection.close()  # SQLite rolls back any uncommitted transaction.


def initialize(path: Path, snapshot: bytes, endpoint: str | None = None) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with transaction(path, write=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            raise VaultError("A database already exists under that vault name.")
        db.execute(
            "CREATE TABLE vault (id INTEGER PRIMARY KEY CHECK(id=1), snapshot BLOB NOT NULL)"
        )
        db.execute(
            "CREATE TABLE sync_base (endpoint TEXT PRIMARY KEY, snapshot BLOB NOT NULL)"
        )
        db.execute("INSERT INTO vault VALUES (1, ?)", (snapshot,))
        if endpoint is not None:
            set_base(db, endpoint, snapshot)


def snapshot_from(db: sqlite3.Connection) -> bytes:
    row = db.execute("SELECT snapshot FROM vault WHERE id=1").fetchone()
    if row is None or not isinstance(row[0], bytes):
        raise VaultError("The vault database is incomplete.")
    return row[0]


def update_snapshot(db: sqlite3.Connection, snapshot: bytes) -> None:
    db.execute("UPDATE vault SET snapshot=? WHERE id=1", (snapshot,))


def set_base(db: sqlite3.Connection, endpoint: str, snapshot: bytes) -> None:
    db.execute("INSERT OR REPLACE INTO sync_base VALUES (?, ?)", (endpoint, snapshot))
