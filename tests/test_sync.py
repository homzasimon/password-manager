import hashlib
import ipaddress
import ssl
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.manager import Vault
from app.models import Entry
from app.sync import WebDAV, download_new, synchronize
from app.utils import VaultError, vault_path


def tls_context(folder):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local test CA")])
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
    )
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    authority = x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski)
    ca = (
        builder.subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
        .add_extension(ski, False)
        .add_extension(authority, False)
        .sign(key, hashes.SHA256())
    )
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert = (
        builder.subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "loopback")])
        )
        .issuer_name(name)
        .public_key(leaf_key.public_key())
        .serial_number(2)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            False,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .add_extension(authority, False)
        .sign(key, hashes.SHA256())
    )
    public = serialization.Encoding.PEM
    (folder / "ca.pem").write_bytes(ca.public_bytes(public))
    (folder / "cert.pem").write_bytes(cert.public_bytes(public))
    (folder / "key.pem").write_bytes(
        leaf_key.private_bytes(
            public, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "cert.pem", folder / "key.pem")
    return context


@pytest.fixture
def dav(tmp_path, monkeypatch):
    state = {
        "data": None,
        "tag": None,
        "reject_put": False,
        "redirect": False,
        "writes": 0,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if state["redirect"]:
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
            elif state["data"] is None:
                self.send_error(404)
            else:
                self.send_response(200)
                self.send_header("ETag", state["tag"])
                self.end_headers()
                self.wfile.write(state["data"])

        def do_PUT(self):
            valid = (
                self.headers.get("If-None-Match") == "*"
                if state["data"] is None
                else self.headers.get("If-Match") == state["tag"]
            )
            if state["reject_put"] or not valid:
                self.send_error(412)
                return
            data = self.rfile.read(int(self.headers["Content-Length"]))
            state.update(
                data=data,
                tag='"' + hashlib.sha256(data).hexdigest() + '"',
                writes=state["writes"] + 1,
            )
            self.send_response(201)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.socket = tls_context(tmp_path).wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ca.pem"))
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    try:
        yield WebDAV(f"https://127.0.0.1:{server.server_port}/vault.pmvault"), state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_real_https_sync_two_devices_and_conflicts(dav, vault, master):
    server, state = dav
    a = Entry.new("https://alpha.test", "login-a", "value-alpha")
    b = Entry.new("https://beta.test", "login-b", "value-beta")
    vault.change(None, a)
    assert "Uploaded" in synchronize(vault, server)
    assert a.password.encode() not in state["data"]
    clone = vault_path("laptop")
    download_new(clone, master, server)
    second = Vault.open(clone, master)
    try:
        updated = replace(a, notes="from desktop")
        vault.change(a, updated)
        second.change(None, b)
        synchronize(vault, server)
        assert "Merged" in synchronize(second, server)
        assert "Downloaded" in synchronize(vault, server)
        assert vault.entries() == second.entries() == [updated, b]
        assert synchronize(vault, server) == "Already in sync."
        second.change(updated, replace(updated, password="laptop edit"))
        vault.change(updated, None)
        synchronize(second, server)
        previous = state["data"]
        with pytest.raises(VaultError, match=a.id):
            synchronize(vault, server)
        assert state["data"] == previous
        assert vault.entries() == [b]
        synchronize(vault, server, "local")
        synchronize(second, server)
        assert second.entries() == [b]
    finally:
        second.lock()


def test_sync_refuses_stale_writes_retries_and_remote_deletion(dav, vault):
    server, state = dav
    synchronize(vault, server)
    before = state["data"]
    entry = Entry.new("local", "", "dummy")
    vault.change(None, entry)
    state["reject_put"] = True
    with pytest.raises(VaultError, match="changed during sync"):
        synchronize(vault, server)
    assert state["data"] == before
    assert vault.entries() == [entry]
    state["reject_put"] = False
    synchronize(vault, server)
    assert state["writes"] == 2
    state["data"] = None
    with pytest.raises(VaultError, match="removed"):
        synchronize(vault, server)
    assert state["data"] is None


def test_sync_refuses_damaged_or_unrelated_remote(dav, vault, master):
    server, state = dav
    synchronize(vault, server)
    state["data"] = state["data"][:-1] + bytes([state["data"][-1] ^ 16])
    with pytest.raises(VaultError, match="authentication"):
        synchronize(vault, server)
    assert vault.entries() == []
    with pytest.raises(VaultError):
        download_new(vault_path("other"), master, server)
    assert not vault_path("other").exists()
    foreign = Vault.create(vault_path("other"), master)
    try:
        with pytest.raises(VaultError, match="another vault"):
            synchronize(foreign, server)
    finally:
        foreign.lock()


def test_refuse_redirect_or_weak_etag(dav, vault):
    server, state = dav
    synchronize(vault, server)
    state["tag"] = 'W/"not-strong"'
    with pytest.raises(VaultError, match="strong ETag"):
        synchronize(vault, server)
    state["redirect"] = True
    with pytest.raises(VaultError, match="302"):
        synchronize(vault, server)


@pytest.mark.parametrize(
    "url",
    [
        "http://cloud.test/a",
        "https://user:pass@cloud.test/a",
        "https://cloud.test/a?token=x",
        "https://cloud.test:bad/a",
    ],
)
def test_sync_requires_clean_https_url(url):
    with pytest.raises(VaultError):
        WebDAV(url)
