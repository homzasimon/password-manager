"""Synchronize one authenticated snapshot with a conditional HTTPS/WebDAV resource."""

import base64
import hashlib
import re
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import crypto, database
from .manager import Vault
from .models import Entry
from .utils import VaultError, read_limited


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class WebDAV:
    def __init__(self, url: str, user: str | None = None, password: str = ""):
        try:
            parts = urlsplit(url)
            valid = (
                parts.scheme == "https"
                and parts.hostname
                and parts.port != 0
                and not (parts.username is not None or parts.query or parts.fragment)
            )
        except ValueError:
            valid = False
        if (
            not valid
            or not url.isascii()
            or any(c.isspace() or not c.isprintable() or c == "\\" for c in url)
        ):
            raise VaultError(
                "Enter a direct HTTPS file URL, without embedded credentials, query or fragment. Percent-encode spaces."
            )
        if user is not None and ":" in user:
            raise VaultError("A WebDAV username cannot contain a colon.")
        self.url = url
        self.endpoint = hashlib.sha256((url + "\0" + (user or "")).encode()).hexdigest()
        self.headers = {"Accept-Encoding": "identity", "Cache-Control": "no-store"}
        if user is not None:
            token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            self.headers["Authorization"] = "Basic " + token
        self.opener = build_opener(NoRedirect())

    def _open(self, request: Request):
        try:
            return self.opener.open(request, timeout=15)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            if code == 404 and request.get_method() == "GET":
                return None
            if code == 412:
                raise VaultError(
                    "The remote vault changed during sync. Retry to compare the latest versions."
                ) from None
            raise VaultError(
                f"The WebDAV server returned HTTP {code}. Check the direct file URL and access permissions."
            ) from None
        except (URLError, OSError, HTTPException, ValueError):
            raise VaultError(
                "Could not reach the WebDAV server over verified HTTPS."
            ) from None

    def get(self) -> tuple[bytes, str] | None:
        response = self._open(Request(self.url, headers=self.headers))
        if response is None:
            return None
        with response:
            tag = response.headers.get("ETag", "")
            if response.status != 200 or not re.fullmatch(r'"[!#-~]*"', tag):
                raise VaultError(
                    "Sync requires a complete response with a strong ETag."
                )
            try:
                data = read_limited(response, crypto.MAX_SIZE)
            except (HTTPException, OSError):
                raise VaultError(
                    "The WebDAV download was interrupted. Retry sync."
                ) from None
        return data, tag

    def put(self, snapshot: bytes, tag: str | None) -> None:
        headers = {**self.headers, "Content-Type": "application/octet-stream"}
        if tag is None:
            headers["If-None-Match"] = "*"
        else:
            headers["If-Match"] = tag
        request = Request(self.url, data=snapshot, headers=headers, method="PUT")
        with self._open(request) as response:
            if response.status not in (200, 201, 204):
                raise VaultError("The WebDAV server did not confirm the upload.")


def merge(
    base: dict[str, Entry],
    local: dict[str, Entry],
    remote: dict[str, Entry],
    conflict: str,
) -> dict[str, Entry]:
    merged = {}
    for entry_id in sorted(base.keys() | local.keys() | remote.keys()):
        old, here, there = base.get(entry_id), local.get(entry_id), remote.get(entry_id)
        if here == old or here == there:
            chosen = there
        elif there == old:
            chosen = here
        elif conflict in ("local", "remote"):
            chosen = here if conflict == "local" else there
        else:
            raise VaultError(
                f"Both copies changed entry {entry_id}. Back up each copy, inspect them, then use --conflict local or --conflict remote."
            )
        if chosen is not None:
            merged[entry_id] = chosen
    return merged


def download_new(path: Path, master: str, server: WebDAV) -> None:
    remote = server.get()
    if remote is None:
        raise VaultError(
            "No vault exists at either location. Use init to create a local vault first."
        )
    Vault.import_snapshot(path, remote[0], master, server.endpoint).lock()


def synchronize(vault: Vault, server: WebDAV, conflict: str = "stop") -> str:
    with database.transaction(vault.path, write=True) as db:
        local = database.snapshot_from(db)
        row = db.execute(
            "SELECT snapshot FROM sync_base WHERE endpoint=?", (server.endpoint,)
        ).fetchone()
        base = row[0] if row else None
        remote = server.get()
        key = vault.session.key()
        current = crypto.unpack(local, vault.header, key)
        if remote is None:
            if base is not None:
                raise VaultError(
                    "The remote file was removed. Your local vault is intact. Choose a new remote file to publish again."
                )
            server.put(local, None)
            database.set_base(db, server.endpoint, local)
            return "Uploaded the encrypted vault."
        snapshot, tag = remote
        if local == snapshot:
            database.set_base(db, server.endpoint, local)
            return "Already in sync."
        other = crypto.unpack(snapshot, vault.header, key)
        if base is None:
            if current != other:
                raise VaultError(
                    "These copies have no shared sync history. Sync to a new local vault name to inspect the remote copy."
                )
            result = other
        else:
            result = merge(
                crypto.unpack(base, vault.header, key), current, other, conflict
            )
        if result == other:
            final = snapshot
            message = "Downloaded the encrypted vault."
        else:
            final = (
                local if result == current else crypto.pack(vault.header, key, result)
            )
            server.put(final, tag)
            message = (
                "Uploaded the encrypted vault."
                if result == current
                else "Merged and synchronized both copies."
            )
        database.update_snapshot(db, final)
        database.set_base(db, server.endpoint, final)
        return message
