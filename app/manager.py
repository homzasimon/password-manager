import logging
from pathlib import Path

from . import crypto, database
from .auth import Session
from .models import Entry
from .utils import VaultError, lock_timeout, read_limited, write_new_file

logger = logging.getLogger(__name__)


class Vault:
    def __init__(self, path: Path, header: bytes, key: bytes, timeout: int):
        self.path = path
        self.header = header
        self.session = Session(key, timeout)

    @classmethod
    def create(cls, path: Path, master: str) -> "Vault":
        timeout = lock_timeout()
        header, key = crypto.new_header(master)
        database.initialize(path, crypto.pack(header, key, {}))
        logger.info("Vault created")
        return cls(path, header, key, timeout)

    @classmethod
    def open(cls, path: Path, master: str) -> "Vault":
        with database.transaction(path) as db:
            data = database.snapshot_from(db)
        header, key = crypto.unwrap(data, master)
        crypto.unpack(data, header, key)
        return cls(path, header, key, lock_timeout())

    @classmethod
    def import_snapshot(
        cls, path: Path, data: bytes, master: str, endpoint: str | None = None
    ) -> "Vault":
        timeout = lock_timeout()
        header, key = crypto.unwrap(data, master)
        crypto.unpack(data, header, key)
        database.initialize(path, data, endpoint)
        logger.info("Encrypted snapshot imported")
        return cls(path, header, key, timeout)

    @classmethod
    def restore(cls, path: Path, backup: Path, master: str) -> "Vault":
        with backup.open("rb") as file:
            data = read_limited(file, crypto.MAX_SIZE)
        return cls.import_snapshot(path, data, master)

    def lock(self) -> None:
        self.session.lock()

    def entries(self, query: str = "") -> list[Entry]:
        key = self.session.key()
        with database.transaction(self.path) as db:
            entries = crypto.unpack(database.snapshot_from(db), self.header, key)
        term = query.casefold()
        matches = (
            entry
            for entry in entries.values()
            if term in entry.website.casefold() or term in entry.username.casefold()
        )
        return sorted(
            matches, key=lambda e: (e.website.casefold(), e.username.casefold(), e.id)
        )

    def find(self, id_prefix: str) -> Entry:
        if not id_prefix:
            raise VaultError("Enter an entry ID.")
        matches = [e for e in self.entries() if e.id.startswith(id_prefix.lower())]
        if len(matches) != 1:
            raise VaultError(
                "Entry ID is missing or ambiguous. Use a longer ID from list."
            )
        return matches[0]

    def change(self, previous: Entry | None, updated: Entry | None) -> None:
        if previous is None and updated is None:
            raise ValueError("An entry is required.")
        if previous and updated and previous.id != updated.id:
            raise ValueError("Entry IDs must match.")
        key = self.session.key()
        entry_id = previous.id if previous else updated.id
        with database.transaction(self.path, write=True) as db:
            entries = crypto.unpack(database.snapshot_from(db), self.header, key)
            if entries.get(entry_id) != previous:
                raise VaultError(
                    "This entry changed in another session. Reopen it before trying again."
                )
            if updated is None:
                del entries[entry_id]
            else:
                entries[entry_id] = updated
            database.update_snapshot(db, crypto.pack(self.header, key, entries))
        logger.info("Vault entry changed")

    def backup(self, destination: Path) -> None:
        key = self.session.key()
        with database.transaction(self.path) as db:
            data = database.snapshot_from(db)
            crypto.unpack(data, self.header, key)
        write_new_file(destination, data)
        logger.info("Encrypted backup exported")
