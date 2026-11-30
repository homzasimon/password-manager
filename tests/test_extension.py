import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.models import Entry
from app.native import SIZE

EXTENSION = Path(__file__).resolve().parents[1] / "extension"
SITE = "https://accounts.example.test"
FORM = '<form><input autocomplete="username"><input id="pw" type="password"><button>Sign in</button></form>'


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        executable = os.environ.get("PM_TEST_CHROME", runtime.chromium.executable_path)
        if not Path(executable).is_file():
            pytest.skip(
                "Install the test browser with python -m playwright install chromium"
            )
        browser = runtime.chromium.launch(executable_path=executable)
        yield browser
        browser.close()


@pytest.mark.parametrize(
    ("html", "origin", "expected"),
    [
        (FORM, SITE, "Login filled."),
        (FORM, "https://other.example.test", "changed"),
        (
            FORM.replace("<form>", '<form action="https://other.example.test/login">'),
            SITE,
            "different website",
        ),
        (
            FORM.replace(
                "<button>", '<button formaction="https://other.example.test/">'
            ),
            SITE,
            "different website",
        ),
        (
            FORM.replace('id="pw"', 'id="pw" autocomplete="new-password"'),
            SITE,
            "one visible",
        ),
        (
            FORM.replace("</form>", '<input type="password"></form>'),
            SITE,
            "one visible",
        ),
        (FORM.replace('id="pw"', 'id="pw" style="display:none"'), SITE, "one visible"),
    ],
)
def test_real_chromium_fill(browser, html, origin, expected):
    page = browser.new_page()
    try:
        page.route(
            SITE + "/**",
            lambda route: route.fulfill(content_type="text/html", body=html),
        )
        page.goto(SITE + "/login")
        page.add_script_tag(path=str(EXTENSION / "fill.js"))
        message = page.evaluate(
            "o => fillLogin(o, 'demo-user', 'demo-password')", origin
        )
        assert expected in message
        success = expected == "Login filled."
        assert page.locator("#pw").input_value() == ("demo-password" if success else "")
        assert page.locator("[autocomplete=username]").input_value() == (
            "demo-user" if success else ""
        )
        assert page.url == SITE + "/login"
    finally:
        page.close()


def test_extension_permissions_are_limited_to_user_action():
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    assert set(manifest["permissions"]) == {"activeTab", "scripting", "nativeMessaging"}
    assert "content_scripts" not in manifest and "host_permissions" not in manifest


def test_popup_unlock_and_fill_through_native_process(browser, vault, master):
    """Exercise the real popup and native process with the browser APIs as the test boundary."""
    entry = Entry.new(SITE + "/login", "sample account", "synthetic password")
    vault.change(None, entry)
    with subprocess.Popen(
        [sys.executable, "-m", "app.native", "--home", str(vault.path.parent)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as host:
        context = browser.new_context()
        try:
            login = context.new_page()
            login.route(
                SITE + "/**", lambda r: r.fulfill(content_type="text/html", body=FORM)
            )
            login.goto(SITE + "/login")
            login.add_script_tag(path=str(EXTENSION / "fill.js"))
            popup = context.new_page()

            def native_request(request):
                data = json.dumps(request).encode()
                host.stdin.write(SIZE.pack(len(data)) + data)
                host.stdin.flush()
                size = SIZE.unpack(host.stdout.read(SIZE.size))[0]
                return json.loads(host.stdout.read(size))

            popup.expose_function("nativeRequest", native_request)
            popup.add_init_script("""
                globalThis.chrome = {
                  tabs: {query: async () => [{id: 42, url: 'https://accounts.example.test/login'}]},
                  runtime: {connectNative() {
                    let receive, disconnect;
                    return {
                      onMessage: {addListener(f) {receive = f;}},
                      onDisconnect: {addListener(f) {disconnect = f;}},
                      postMessage: m => nativeRequest(m).then(receive),
                      disconnect: () => disconnect()
                    };
                  }},
                  scripting: {executeScript: details => new Promise(resolve => {
                    window.testFill = {args: details.args, resolve};
                  })}
                };
            """)
            assets = {
                "popup.html": "text/html",
                "popup.css": "text/css",
                "popup.js": "text/javascript",
                "fill.js": "text/javascript",
            }

            def asset(route):
                name = route.request.url.rsplit("/", 1)[-1]
                route.fulfill(
                    content_type=assets[name], body=(EXTENSION / name).read_bytes()
                )

            popup.route("https://popup.test/**", asset)
            popup.goto("https://popup.test/popup.html")
            popup.locator("#master").fill("incorrect")
            popup.get_by_role("button", name="Unlock vault").click()
            popup.get_by_role("status").filter(has_text="Incorrect master").wait_for()
            assert popup.locator("#master").input_value() == ""
            popup.locator("#master").fill(master)
            popup.get_by_role("button", name="Unlock vault").click()
            popup.get_by_role("button", name="Fill login").wait_for()
            assert popup.locator("#account").input_value() == entry.id
            popup.get_by_role("button", name="Fill login").click()
            popup.wait_for_function("() => Boolean(window.testFill)")
            args = popup.evaluate("window.testFill.args")
            result = login.evaluate("args => fillLogin(...args)", args)
            popup.evaluate(
                "value => window.testFill.resolve([{result: value}])", result
            )
            popup.get_by_role("status").filter(has_text="Login filled.").wait_for()
            assert login.locator("#pw").input_value() == entry.password
            assert popup.locator("#unlock").is_visible()
        finally:
            host.stdin.close()
            context.close()
