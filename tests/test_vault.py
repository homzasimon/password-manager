import os
import sqlite3
import string
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from app import crypto, database
from app.auth import Session
from app.generator import generate, strength
from app.manager import Vault
from app.models import Entry
from app.utils import Locked, VaultError, vault_names, vault_path


def test_round_trip_encryption_and_search(vault, master, tmp_path):
    entry = Entry.new(
        "https://vault-example.invalid",
        "Žofia-Personal",
        "fixture-password-421",
        "private note",
    )
    vault.change(None, entry)
    duplicate = Entry.new(entry.website, entry.username, "another password")
    vault.change(None, duplicate)
    assert {e.id for e in vault.entries("ŽOFIA")} == {entry.id, duplicate.id}
    assert vault.find(entry.id[:12]) == entry
    assert vault.entries("fixture-password") == []
    backup = tmp_path / "personal.pmvault"
    vault.backup(backup)
    assert vault_names() == ["personal"]
    for data in (backup.read_bytes(), vault.path.read_bytes()):
        for field in (
            master,
            entry.website,
            entry.username,
            entry.password,
            entry.notes,
        ):
            assert field.encode() not in data
    if os.name == "posix":
        assert vault.path.stat().st_mode & 0o077 == backup.stat().st_mode & 0o077 == 0
    other = Vault.restore(vault_path("restored"), backup, master)
    try:
        assert other.find(entry.id) == entry
    finally:
        other.lock()
    vault.lock()
    with pytest.raises(Locked):
        vault.entries()
    reopened = Vault.open(vault.path, master)
    try:
        updated = replace(entry, password="changed-value", notes="")
        reopened.change(entry, updated)
        assert reopened.find(entry.id) == updated
        reopened.change(updated, None)
        assert reopened.entries() == [duplicate]
    finally:
        reopened.lock()


def test_stale_writes_and_concurrent_additions(vault, master):
    second = Vault.open(vault.path, master)
    try:
        first = Entry.new("site-a", "", "a")
        another = Entry.new("site-b", "", "b")
        barrier = threading.Barrier(2)

        def add(session, entry):
            barrier.wait(timeout=5)
            session.change(None, entry)

        with ThreadPoolExecutor(2) as pool:
            results = [
                pool.submit(add, vault, first),
                pool.submit(add, second, another),
            ]
            for result in results:
                result.result()
        second.change(first, replace(first, password="new"))
        with pytest.raises(VaultError, match="another session"):
            vault.change(first, None)
        assert vault.find(first.id).password == "new"
        assert vault.find(another.id) == another
    finally:
        second.lock()


def test_backups_refuse_overwrite_and_invalid_import(vault, master, tmp_path):
    dest = tmp_path / "snapshot"
    vault.backup(dest)
    original = dest.read_bytes()
    with pytest.raises(VaultError, match="exists"):
        vault.backup(dest)
    with pytest.raises(VaultError, match="exists"):
        Vault.restore(vault.path, dest, master)
    missing = vault_path("new")
    with pytest.raises(VaultError, match="master password"):
        Vault.restore(missing, dest, "incorrect master")
    assert not missing.exists()
    damaged = original[:-1] + bytes([original[-1] ^ 1])
    dest.write_bytes(damaged)
    with pytest.raises(VaultError, match="authentication"):
        Vault.restore(missing, dest, master)
    assert not missing.exists()
    assert vault.entries() == []


def test_wrong_password_tampering_and_randomized_encryption(vault, master):
    with pytest.raises(VaultError, match="master password"):
        Vault.open(vault.path, "another master password")
    with database.transaction(vault.path, write=True) as db:
        data = database.snapshot_from(db)
        head, key = crypto.unwrap(data, master)
        assert crypto.pack(head, key, {}) != crypto.pack(head, key, {})
        damaged = bytearray(data)
        damaged[-2] ^= 128
        database.update_snapshot(db, bytes(damaged))
    with pytest.raises(VaultError, match="authentication"):
        vault.entries()
    with pytest.raises(VaultError, match="authentication"):
        Vault.open(vault.path, master)
    with pytest.raises(VaultError, match="format"):
        crypto.unwrap(b"broken", master)


def test_failed_operation_preserves_data(vault, monkeypatch):
    entry = Entry.new("test", "", "value")
    vault.change(None, entry)

    def fail(_db, _data):
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(database, "update_snapshot", fail)
    with pytest.raises(VaultError):
        vault.change(entry, None)
    assert vault.find(entry.id) == entry


def test_session_automatically_releases_key_and_activity_renews():
    session = Session(b"x" * 32, 0.3)
    try:
        time.sleep(0.16)
        assert session.key()
        time.sleep(0.18)
        assert not session.locked
        limit = time.monotonic() + 2
        while session._key is not None and time.monotonic() < limit:
            time.sleep(0.02)
        assert session._key is None
        with pytest.raises(Locked):
            session.key()
    finally:
        session.lock()


@pytest.mark.parametrize(
    "name", ["../private", "/tmp/file", "CON", "con", "com1", "x/y", "a.db", "-", ""]
)
def test_vault_names_are_local(name):
    with pytest.raises(VaultError):
        vault_path(name)


def test_master_minimum_and_missing_vault(master):
    path = vault_path("work")
    with pytest.raises(VaultError, match="15"):
        Vault.create(path, "short")
    with pytest.raises(VaultError, match="does not exist"):
        Vault.open(path, master)
    assert not path.exists()


def test_generator_and_strength():
    for length in (4, 17, 256):
        password = generate(length)
        assert len(password) == length
        for group in (
            string.ascii_lowercase,
            string.ascii_uppercase,
            string.digits,
            string.punctuation,
        ):
            assert any(c in group for c in password)
    assert generate(25, lower=False, upper=False, symbols=False).isdigit()
    with pytest.raises(VaultError):
        generate(2)
    with pytest.raises(VaultError):
        generate(20, lower=False, upper=False, digits=False, symbols=False)
    assert (
        strength("apples" * 6) == strength("Password123456!") == strength("") == "weak"
    )
    assert strength("a unique and lengthy fixture phrase") == "strong"
