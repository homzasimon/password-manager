import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.models import Entry
from app.native import (
    HOST,
    MAX_MESSAGE,
    SIZE,
    BrowserSession,
    https_origin,
    install,
    serve,
)
from app.utils import VaultError


@pytest.mark.parametrize(
    ("site", "origin"),
    [
        ("https://EXAMPLE.test:443/login", "https://example.test"),
        ("https://example.test:444/a", "https://example.test:444"),
        ("https://[::1]:8443/", "https://[::1]:8443"),
        ("http://example.test", None),
        ("example.test", None),
        ("https://example.test@other.test", None),
        ("https://bücher.test", None),
        ("https://example.test\\@other.test", None),
        ("https://exa mple.test", None),
    ],
)
def test_origin_rules(site, origin):
    assert https_origin(site) == origin


def test_browser_session_scopes_entries_and_clears_on_failed_unlock(vault, master):
    own = Entry.new("https://example.test/login", "own", "fill-me")
    other = Entry.new("https://accounts.example.test", "subdomain", "different")
    vault.change(None, own)
    vault.change(None, other)
    session = BrowserSession()
    origin = "https://example.test"
    unlock = {
        "action": "unlock",
        "vault": "personal",
        "master": master,
        "origin": origin,
    }
    try:
        response = session.handle(unlock)
        assert response["accounts"] == [{"id": own.id, "username": "own"}]
        assert own.password not in json.dumps(response)
        fill = {"action": "fill", "id": own.id, "origin": origin}
        assert session.handle(fill)["password"] == own.password
        for request in (
            {**fill, "origin": "https://other.test"},
            {**fill, "id": other.id},
        ):
            with pytest.raises(VaultError):
                session.handle(request)
        with pytest.raises(VaultError):
            session.handle({**unlock, "master": "wrong"})
        with pytest.raises(VaultError):
            session.handle(fill)
    finally:
        session.close()


def frame(obj):
    data = json.dumps(obj).encode()
    return SIZE.pack(len(data)) + data


@pytest.mark.parametrize(
    "bad", [b"\x01", SIZE.pack(0), SIZE.pack(MAX_MESSAGE + 1), SIZE.pack(10) + b"x"]
)
def test_truncated_or_oversized_frames(bad):
    out = io.BytesIO()
    serve(io.BytesIO(bad), out)
    assert not out.getvalue()


@pytest.mark.skipif(
    sys.platform != "linux", reason="Linux registration path and launcher"
)
def test_install_and_launch_actual_native_host(tmp_path, monkeypatch, vault, master):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    ext = "a" * 32
    manifest = install(ext, "chromium")
    config = json.loads(manifest.read_text())
    assert config["name"] == HOST and config["allowed_origins"] == [
        "chrome-extension://" + ext + "/"
    ]
    assert manifest.parent == tmp_path / "config/chromium/NativeMessagingHosts"
    launcher = Path(config["path"])
    assert os.access(launcher, os.X_OK)
    test_entry = Entry.new("https://fixture.test", "user", "dummy")
    vault.change(None, test_entry)
    packet = frame(
        {
            "action": "unlock",
            "origin": "https://fixture.test",
            "master": master,
            "vault": "personal",
        }
    )
    process = subprocess.run(
        [str(launcher)], input=packet, capture_output=True, check=True, timeout=15
    )
    size = SIZE.unpack(process.stdout[:4])[0]
    assert len(process.stdout) == 4 + size
    assert json.loads(process.stdout[4:])["accounts"] == [
        {"id": test_entry.id, "username": "user"}
    ]
    assert process.stderr == b""


def test_reject_invalid_extension_id():
    with pytest.raises(VaultError):
        install("*", "chrome")
