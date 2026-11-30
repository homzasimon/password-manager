"""Chromium native messaging host and per-user registration."""

import argparse
import ipaddress
import json
import os
import re
import shlex
import struct
import sys
import tempfile
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

from .manager import Vault
from .utils import VaultError, home_dir, load_config, lock_timeout, vault_path

HOST = "com.homzasimon.password_manager"
SIZE = struct.Struct("=I")
MAX_MESSAGE = 96 * 1024


def https_origin(url: str) -> str | None:
    if (
        not isinstance(url, str)
        or "\\" in url
        or any(not c.isprintable() or c.isspace() for c in url)
    ):
        return None
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
        if (
            parts.scheme != "https"
            or not host
            or parts.username is not None
            or not host.isascii()
        ):
            return None
        if ":" in host:
            host = f"[{ipaddress.IPv6Address(host).compressed}]"
        elif not re.fullmatch(r"[a-z0-9.-]+", host):
            return None
        return (
            "https://" + host + (f":{port}" if port is not None and port != 443 else "")
        )
    except ValueError:
        return None


class BrowserSession:
    def __init__(self):
        self.vault: Vault | None = None
        self.origin: str | None = None

    def close(self) -> None:
        if self.vault:
            self.vault.lock()
        self.vault, self.origin = None, None

    def handle(self, request: dict) -> dict:
        if not isinstance(request, dict):
            raise VaultError("Malformed browser request.")
        if request.get("action") == "lock":
            self.close()
            return {}
        if request.get("action") == "unlock":
            self.close()
            origin = https_origin(request.get("origin", ""))
            if not origin or request.get("origin") != origin:
                raise VaultError("Open an HTTPS website first.")
            self.vault = Vault.open(
                vault_path(request.get("vault", "personal")), request.get("master", "")
            )
            self.origin = origin
            matches = [
                {"id": e.id, "username": e.username}
                for e in self.vault.entries()
                if https_origin(e.website) == origin
            ]
            return {"accounts": matches, "timeout": lock_timeout()}
        if (
            request.get("action") == "fill"
            and self.vault
            and request.get("origin") == self.origin
        ):
            entry_id = request.get("id")
            if not isinstance(entry_id, str) or not re.fullmatch(
                "[0-9a-f]{32}", entry_id
            ):
                raise VaultError("Select an account for this website.")
            entry = self.vault.find(entry_id)
            if https_origin(entry.website) == self.origin:
                return {"username": entry.username, "password": entry.password}
        raise VaultError(
            "Unlock the vault for this website and select a matching account."
        )


def serve(source: BinaryIO, sink: BinaryIO) -> None:
    session = BrowserSession()
    try:
        while prefix := source.read(SIZE.size):
            if len(prefix) != SIZE.size:
                break
            length = SIZE.unpack(prefix)[0]
            if not 0 < length <= MAX_MESSAGE:
                break
            payload = source.read(length)
            if len(payload) != length:
                break
            try:
                reply = {"ok": True, **session.handle(json.loads(payload))}
            except VaultError as exc:
                reply = {"ok": False, "error": str(exc)}
            except (OSError, ValueError, RecursionError):
                reply = {
                    "ok": False,
                    "error": "Could not read the vault or browser request.",
                }
            finally:
                del payload
            data = json.dumps(reply, separators=(",", ":")).encode()
            if len(data) >= 1024 * 1024:
                data = b'{"ok":false,"error":"Too many accounts for one browser response."}'
            sink.write(SIZE.pack(len(data)) + data)
            sink.flush()
            del reply, data
    finally:
        session.close()


def atomic_text(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(text.encode())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def install(extension_id: str, browser: str) -> Path:
    if not re.fullmatch("[a-p]{32}", extension_id):
        raise VaultError("Copy the 32-letter ID from your browser's extensions page.")
    folder = home_dir().resolve() / "browser-host" / browser
    project = Path(__file__).resolve().parents[1]
    home = str(home_dir().resolve())
    if sys.platform == "win32":
        import winreg

        def batch_quote(value: str) -> str:
            return '"' + value.replace("%", "%%") + '"'

        launcher = folder / "host.cmd"
        atomic_text(
            launcher,
            "@echo off\r\nsetlocal DisableDelayedExpansion\r\ncd /d "
            + batch_quote(str(project))
            + " || exit /b 1\r\n"
            + batch_quote(sys.executable)
            + " -m app.native --home "
            + batch_quote(home)
            + "\r\n",
        )
        dest = folder
        vendor = {
            "chrome": r"Google\Chrome",
            "chromium": "Chromium",
            "edge": r"Microsoft\Edge",
        }[browser]
    else:
        launcher = folder / "host"
        body = f"#!/bin/sh\ncd {shlex.quote(str(project))} || exit 1\nexec {shlex.quote(sys.executable)} -m app.native --home {shlex.quote(home)}\n"
        atomic_text(launcher, body, 0o700)
        if sys.platform == "darwin":
            vendor = {
                "chrome": "Google/Chrome",
                "chromium": "Chromium",
                "edge": "Microsoft Edge",
            }[browser]
            base = Path.home() / "Library/Application Support"
        else:
            vendor = {
                "chrome": "google-chrome",
                "chromium": "chromium",
                "edge": "microsoft-edge",
            }[browser]
            base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        dest = base / vendor / "NativeMessagingHosts"
    manifest = dest / (HOST + ".json")
    atomic_text(
        manifest,
        json.dumps(
            {
                "name": HOST,
                "description": "Local password vault",
                "path": str(launcher),
                "type": "stdio",
                "allowed_origins": [f"chrome-extension://{extension_id}/"],
            },
            indent=2,
        )
        + "\n",
    )
    if sys.platform == "win32":
        registry_path = "Software\\" + vendor + "\\NativeMessagingHosts\\" + HOST
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, registry_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest))
    return manifest


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--home", required=True)
    os.environ["PM_HOME"] = args.parse_args().home
    load_config()
    if sys.platform == "win32":
        import msvcrt

        for stream in (sys.stdin, sys.stdout):
            msvcrt.setmode(stream.fileno(), os.O_BINARY)
    try:
        serve(sys.stdin.buffer, sys.stdout.buffer)
    except BrokenPipeError:
        pass
