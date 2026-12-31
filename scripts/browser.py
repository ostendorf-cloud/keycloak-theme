# SPDX-License-Identifier: Apache-2.0
import argparse
import hmac
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from fixture import ready, server
from package_theme import package


def check(value: object, description: str) -> None:
    if not value:
        raise AssertionError(description)


def otp(secret: str, now: float) -> str:
    counter = int(now // 30).to_bytes(8)
    digest = hmac.digest(secret.encode(), counter, "sha1")
    index = digest[-1] & 15
    number = int.from_bytes(digest[index : index + 4]) & 0x7FFFFFFF
    return f"{number % 1000000:06d}"


class Client(BaseHTTPRequestHandler):
    def do_GET(self):
        params = parse_qs(urlsplit(self.path).query)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"signed in" if "code" in params else b"signed out")

    def log_message(self, *args):
        pass


def call(url: str, payload: dict | None = None, method: str | None = None):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data, {"Content-Type": "application/json"}, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)["value"]
    except HTTPError as exc:
        reason = json.load(exc)["value"]["error"]
        raise RuntimeError(f"WebDriver {reason}") from None


class Browser:
    def __init__(self, endpoint: str, binary: Path, origin: str, callback: str):
        chrome = {"binary": str(binary), "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        caps = {
            "goog:chromeOptions": chrome,
            "goog:loggingPrefs": {"browser": "ALL", "performance": "ALL"},
            "unhandledPromptBehavior": "ignore",
        }
        session = call(endpoint + "/session", {"capabilities": {"alwaysMatch": caps}})
        self.url = endpoint + "/session/" + session["sessionId"]
        self.debug = session["capabilities"]["goog:chromeOptions"]["debuggerAddress"]
        self.origin = origin
        self.callback = callback
        self.audited = set()

    def send(self, path, data=None):
        return call(self.url + "/" + path, data)

    def js(self, script, *args):
        return self.send("execute/sync", {"script": script, "args": list(args)})

    def cdp(self, cmd, **params):
        return self.send("goog/cdp/execute", {"cmd": cmd, "params": params})

    def visit(self, url):
        self.send("url", {"url": url})

    def wait(self, selector):
        for _ in range(80):
            if self.js("return !!document.querySelector(arguments[0])", selector):
                return
            time.sleep(0.1)
        raise AssertionError(f"Missing {selector}")

    def click(self, selector):
        self.wait(selector)
        self.js("document.querySelector(arguments[0]).click()", selector)

    def type(self, selector, text):
        self.wait(selector)
        element = self.send("element", {"using": "css selector", "value": selector})
        self.send(f"element/{next(iter(element.values()))}/value", {"text": text})

    def logs(self):
        for item in self.send("log", {"type": "browser"}):
            check(item["level"] != "SEVERE" or item["source"] == "network", "Script or CSP error")
        for item in self.send("log", {"type": "performance"}):
            event = json.loads(item["message"])["message"]
            if event["method"] == "Network.requestWillBeSent":
                target = event["params"]["request"]["url"]
                check(
                    target.startswith((self.origin + "/", self.callback + "/", "data:")),
                    "Unexpected request origin",
                )
            if event["method"] == "Network.responseReceived":
                response = event["params"]["response"]
                if event["params"]["type"] != "Document":
                    check(response["status"] < 400, "Broken page resource")

    def audit(self, name):
        self.logs()
        check(self.js("return document.querySelectorAll('h1').length===1"), "Heading")
        check(self.js("return document.documentElement.scrollWidth<=innerWidth"), "Overflow")
        if name in self.audited:
            return
        self.audited.add(name)
        self.cdp(
            "Emulation.setDeviceMetricsOverride",
            width=360,
            height=420,
            deviceScaleFactor=2,
            mobile=False,
        )
        check(
            self.js("return document.documentElement.scrollWidth<=innerWidth"),
            "Overflow at double scale",
        )
        self.cdp("Emulation.clearDeviceMetricsOverride")
        score = lighthouse(self.debug)
        print(name, score, flush=True)
        check(score == "100", "Accessibility audit failed")


def lighthouse(debug: str) -> str:
    # Snapshot the active page. A new navigation would consume a one-time action URL.
    api = """
    import {startFlow} from 'lighthouse';
    import puppeteer from 'puppeteer-core';
    const browser=await puppeteer.connect({browserURL:'http://'+process.argv[1],
      defaultViewport:null});
    const [page]=await browser.pages();
    const flow=await startFlow(page,{configContext:{settingsOverrides:{
      onlyCategories:['accessibility'],disableStorageReset:true}}});
    await flow.snapshot();
    const {lhr}=(await flow.createFlowResult()).steps[0];
    const failures=lhr.categories.accessibility.auditRefs
      .map(r=>lhr.audits[r.id]).filter(a=>a.score===0).map(a=>a.id);
    console.log(failures.length?failures.join(','):Math.round(lhr.categories.accessibility.score*100));
    await browser.disconnect();
    """
    folder = Path(shutil.which("lighthouse")).resolve().parent
    result = subprocess.run(
        ["node", "--input-type=module", "-e", api, debug],
        cwd=folder.parent / "lighthouse",
        capture_output=True,
        text=True,
        timeout=60,
    )
    check(result.returncode == 0, "Lighthouse could not inspect the current page")
    return result.stdout.strip()


@contextmanager
def driver(binary: Path, executable: Path, origin: str, callback: str) -> Iterator[Browser]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    endpoint = f"http://127.0.0.1:{port}"
    with subprocess.Popen(
        [executable, f"--port={port}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as process:
        try:
            ready(endpoint + "/status", 10)
            browser = Browser(endpoint, binary, origin, callback)
            try:
                yield browser
            finally:
                call(browser.url, method="DELETE")
        finally:
            process.terminate()


def tools(directory: Path) -> tuple[Path, Path]:
    def install(tool: str) -> Path:
        subprocess.run(
            [
                "browsers",
                "install",
                f"{tool}@{os.environ['CHROME_VERSION']}",
                "--path",
                str(directory),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return next(p for p in directory.rglob(tool) if p.is_file())

    return install("chrome-headless-shell"), install("chromedriver")


def authenticated(b: Browser):
    for _ in range(60):
        if b.send("url").startswith(b.callback + "/?"):
            break
        time.sleep(0.1)
    check(
        b.js("return document.body.innerText.trim()") == "signed in", "Client did not receive code"
    )


def password_login(b: Browser, user: str, password: str):
    b.type("#username", user)
    b.type("#password", password + "\ue007")


def flows(b: Browser, language: str, password: str):
    endpoint = f"{b.origin}/realms/{language}/protocol/openid-connect"
    auth = (
        endpoint
        + "/auth?client_id=demo&response_type=code&scope=openid&redirect_uri="
        + b.callback
        + "/&ui_locales="
        + language
    )
    logout = endpoint + "/logout?client_id=demo&post_logout_redirect_uri=" + b.callback + "/"

    def end():
        authenticated(b)
        b.visit(auth + "&prompt=none")
        authenticated(b)
        b.visit(logout)
        b.wait("#kc-logout")
        b.audit("logout")
        b.click("#kc-logout")
        b.visit(auth + "&prompt=none")
        check("login_required" in b.send("url"), "Session survived logout")
        b.visit(auth)
        b.wait("#username")

    b.visit(auth.replace("client_id=demo", "client_id=escaped"))
    check(
        b.js("return document.querySelector('.intro p').textContent.includes('<b>Demo</b>')"),
        "Client name interpreted as markup",
    )
    b.visit(auth)
    b.wait("#password")
    check(b.js("return document.documentElement.lang").startswith(language), "Wrong language")
    check(b.js("return document.querySelectorAll('footer a').length") == 2, "Legal links")
    check(not b.js("return !!document.querySelector('#rememberMe,#kc-registration')"), "Features")
    b.audit("login")
    expected = "Continue to " if language == "en" else "Weiter zu "
    check(
        b.js("return document.querySelector('.intro p').textContent") == expected + "OpenBao",
        "Destination message",
    )
    b.js("""
        const select = document.querySelector('#language');
        select.selectedIndex = 1 - select.selectedIndex;
        select.dispatchEvent(new Event('change'));
    """)
    other = "de" if language == "en" else "en"
    b.wait(f'html[lang^="{other}"]')
    b.visit(auth)
    colors = []
    for scheme in ("light", "dark"):
        b.cdp(
            "Emulation.setEmulatedMedia",
            features=[{"name": "prefers-color-scheme", "value": scheme}],
        )
        colors.append(b.js("return getComputedStyle(document.body).backgroundColor"))
    check(colors[0] != colors[1], "Did not follow device")
    b.js("document.querySelector('#username').focus()")
    b.type("#username", "\ue004")
    check(b.js("return document.activeElement.id") == "password", "Password tab order")
    b.click("[data-password-toggle]")
    check(b.js("return document.querySelector('#password').type") == "text", "Reveal password")
    b.click("[data-password-toggle]")
    b.click("#appearance")
    b.visit(auth)
    check(b.js("return document.documentElement.dataset.mode") == "light", "Saved appearance")
    b.click("#appearance")
    b.click("#appearance")
    password_login(b, "demo", secrets.token_urlsafe())
    b.wait("#input-error")
    b.audit("wrong password")
    check("session_code=" not in b.send("url"), "One-time code left in browser history")
    check(
        b.js("return document.querySelector('#password').ariaInvalid") == "true",
        "Missing password error state",
    )
    check(b.js("return !document.querySelector('#password').value"), "Password retained")
    b.type("#password", password + "\ue007")
    end()

    password_login(b, "otp", password)
    b.wait("#totp")
    b.audit("setup")
    secret = b.js("return document.querySelector('[name=totpSecret]').value")
    b.type("#userLabel", "Demo")
    b.type("#totp", otp(secret, time.time()))
    b.click("#saveTOTPBtn")
    end()
    password_login(b, "otp", password)
    b.wait("#otp")
    b.audit("otp")
    time.sleep(31 - time.time() % 30)
    b.type("#otp", otp(secret, time.time()) + "\ue007")
    end()

    password_login(b, "key", password)
    b.wait("#registerWebAuthn")
    b.audit("register")
    b.cdp("WebAuthn.enable")
    options = {
        "protocol": "ctap2",
        "transport": "internal",
        "hasResidentKey": True,
        "hasUserVerification": True,
        "isUserVerified": True,
        "automaticPresenceSimulation": True,
    }
    device = b.cdp("WebAuthn.addVirtualAuthenticator", options=options)
    b.click("#registerWebAuthn")
    for _ in range(60):
        try:
            b.send("alert/accept", {})
            break
        except RuntimeError:
            time.sleep(0.1)
    authenticated(b)
    credentials = b.cdp("WebAuthn.getCredentials", **device)["credentials"]
    check(len(credentials) == 1, "No discoverable passkey")
    b.cdp("WebAuthn.disable")
    end()
    # Restoring the virtual device after navigation keeps it independent of the renderer.
    b.cdp("WebAuthn.enable")
    device = b.cdp("WebAuthn.addVirtualAuthenticator", options=options)
    b.cdp("WebAuthn.addCredential", **device, credential=credentials[0])
    b.click("#authenticateWebAuthnButton")
    authenticated(b)
    b.cdp("WebAuthn.disable")
    end()

    password_login(b, "profile", password)
    b.wait("#kc-update-profile-form")
    b.audit("profile")
    b.click("#kc-update-profile-form [type=submit]")
    end()
    password_login(b, "change", password)
    b.wait("#password-new")
    b.audit("change")
    replacement = secrets.token_urlsafe()
    b.type("#password-new", replacement)
    b.type("#password-confirm", replacement + "\ue007")
    end()
    b.visit(auth.replace("client_id=demo", "client_id=missing"))
    b.wait("#kc-error-message")
    b.audit("error")


def separate(b: Browser, password: str):
    auth = b.origin + "/realms/split/protocol/openid-connect/auth?client_id=demo&response_type=code"
    b.visit(auth + "&redirect_uri=" + b.callback + "/")
    b.wait("#username")
    b.audit("username")
    check(b.js("return !!document.querySelector('#rememberMe')"), "Missing option")
    check(not b.js("return !!document.querySelector('#language,.intro p,#password')"), "Fallback")
    old = b.js("return document.querySelector('#kc-form-login').action")
    b.type("#username", "demo\ue007")
    b.wait("#password")
    b.audit("password")
    b.js("document.querySelector('#kc-form-login').action=arguments[0]", old)
    b.click("#kc-login")
    b.wait("#loginContinueLink")
    b.audit("expired")
    b.click("#loginContinueLink")
    b.wait("#password")
    b.type("#password", password + "\ue007")
    authenticated(b)
    b.visit(b.origin + "/realms/split/protocol/openid-connect/logout?client_id=demo")
    b.click("#kc-logout")
    b.wait("#kc-info-message")
    b.audit("info")
    for realm_name, selector in [
        ("choice", "#kc-select-credential-form"),
        ("security", "#kc-form-webauthn"),
    ]:
        b.visit(auth.replace("/split/", f"/{realm_name}/") + "&redirect_uri=" + b.callback + "/")
        if realm_name == "choice":
            b.click("#try-another-way")
        b.wait(selector)
        b.audit(realm_name)


def main(argv: Sequence[str] | None = None) -> int:
    argparse.ArgumentParser().parse_args(argv)
    password = secrets.token_urlsafe()
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Client) as http,
    ):
        directory = Path(tmp)
        package(Path(__file__).resolve().parents[1], directory / "keycloak-theme.jar")
        callback = f"http://localhost:{http.server_port}"
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with server(directory, password, callback) as origin:
                binary, executable = tools(directory)
                for language in ("en", "de", "split"):
                    with driver(binary, executable, origin, callback) as b:
                        if language == "split":
                            separate(b, password)
                        else:
                            flows(b, language, password)
                        b.logs()
            for imprint, privacy in [
                ("https://example.org/legal", "javascript:void(0)"),
                ("", "https://example.org/privacy"),
            ]:
                with (
                    server(directory, password, callback, imprint, privacy) as origin,
                    driver(binary, executable, origin, callback) as page,
                ):
                    page.visit(
                        origin
                        + "/realms/en/protocol/openid-connect/auth?client_id=demo"
                        + "&response_type=code&redirect_uri="
                        + callback
                        + "/"
                    )
                    page.wait("#username")
                    links = page.js(
                        "return [...document.querySelectorAll('footer a')].map(a=>a.href)"
                    )
                    check(links == [imprint or privacy], "Legal link isolation")
                    page.logs()
        finally:
            http.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
