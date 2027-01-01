# SPDX-License-Identifier: Apache-2.0
import argparse
import hmac
import json
import os
import re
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

ROOT = Path(__file__).resolve().parents[1]
# The browser job grants user namespaces to the Chrome executable at this path.
BROWSERS = ROOT / ".tmp" / "browsers"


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
    def do_GET(self) -> None:
        params = parse_qs(urlsplit(self.path).query)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"signed in" if "code" in params else b"signed out")

    def log_message(self, format: str, *args: object) -> None:
        pass


def mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError("Expected a JSON object")
    return value


def string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected a string")
    return value


def items(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a list")
    return value


def call(url: str, payload: dict[str, object] | None = None, method: str | None = None) -> object:
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data, {"Content-Type": "application/json"}, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return mapping(json.load(response))["value"]
    except HTTPError as exc:
        reason = string(mapping(mapping(json.load(exc))["value"])["error"])
        raise RuntimeError(f"WebDriver {reason}") from None


class Browser:
    def __init__(self, endpoint: str, binary: Path, origin: str, callback: str) -> None:
        chrome = {
            "binary": str(binary),
            "args": [
                "--headless=new",
                "--window-size=1440,900",
                "--disable-dev-shm-usage",
            ],
        }
        caps = {
            "goog:chromeOptions": chrome,
            "goog:loggingPrefs": {"browser": "ALL", "performance": "ALL"},
            "unhandledPromptBehavior": "ignore",
        }
        session = mapping(call(endpoint + "/session", {"capabilities": {"alwaysMatch": caps}}))
        self.url = endpoint + "/session/" + string(session["sessionId"])
        self.debug = string(
            mapping(mapping(session["capabilities"])["goog:chromeOptions"])["debuggerAddress"]
        )
        self.origin = origin
        self.callback = callback
        self.audited: set[str] = set()

    def send(self, path: str, data: dict[str, object] | None = None) -> object:
        return call(self.url + "/" + path, data)

    def js(self, script: str, *args: object) -> object:
        return self.send("execute/sync", {"script": script, "args": list(args)})

    def cdp(self, cmd: str, **params: object) -> dict[str, object]:
        return mapping(self.send("goog/cdp/execute", {"cmd": cmd, "params": params}))

    def visit(self, url: str) -> None:
        self.send("url", {"url": url})

    def wait(self, selector: str) -> None:
        for _ in range(80):
            if self.js("return !!document.querySelector(arguments[0])", selector):
                return
            time.sleep(0.1)
        raise AssertionError(f"Missing {selector}")

    def verify_sandbox(self) -> None:
        self.visit("chrome://sandbox")
        self.wait("#sandbox-status tr")
        status = mapping(
            self.js("""
                return Object.fromEntries([...document.querySelectorAll('#sandbox-status tr')]
                    .map(row => [...row.cells].map(cell => cell.innerText.trim())))
            """)
        )
        check(status.get("Layer 1 Sandbox") == "Namespace", "Missing Chrome namespace sandbox")
        check(status.get("PID namespaces") == "Yes", "Missing Chrome PID namespaces")
        check(status.get("Seccomp-BPF sandbox") == "Yes", "Missing Chrome seccomp-BPF sandbox")
        print("Chrome sandbox active with PID namespaces and seccomp-BPF", flush=True)
        self.clear_internal_logs()

    def zoom(self) -> None:
        self.visit("chrome://settings/appearance")
        self.js("chrome.settingsPrivate.setDefaultZoom(2)")
        self.clear_internal_logs()

    def clear_internal_logs(self) -> None:
        self.visit("about:blank")
        for log in ("browser", "performance"):
            self.send("log", {"type": log})

    def key(self, value: str) -> None:
        self.send(
            "actions",
            {
                "actions": [
                    {
                        "type": "key",
                        "id": "keyboard",
                        "actions": [
                            {"type": kind, "value": value} for kind in ("keyDown", "keyUp")
                        ],
                    }
                ]
            },
        )

    def focus(self, selector: str) -> None:
        self.wait(selector)
        for _ in range(40):
            if self.js("return document.activeElement.matches(arguments[0])", selector):
                return
            self.key("\ue004")
        raise AssertionError(f"Unreachable by Tab: {selector}")

    def activate(self, selector: str) -> None:
        self.focus(selector)
        self.key("\ue007")

    def type(self, selector: str, text: str) -> None:
        self.focus(selector)
        element = mapping(self.send("element/active"))
        identifier = string(element["element-6066-11e4-a52e-4f735466cecf"])
        self.send(f"element/{identifier}/value", {"text": text})

    def logs(self) -> None:
        for entry in items(self.send("log", {"type": "browser"})):
            item = mapping(entry)
            check(item["level"] != "SEVERE" or item["source"] == "network", "Script or CSP error")
        for entry in items(self.send("log", {"type": "performance"})):
            event = mapping(mapping(json.loads(string(mapping(entry)["message"])))["message"])
            params = mapping(event["params"])
            if event["method"] == "Network.requestWillBeSent":
                target = string(mapping(params["request"])["url"])
                check(
                    target.startswith((self.origin + "/", self.callback + "/", "data:")),
                    "Unexpected request origin",
                )
            if event["method"] == "Network.responseReceived" and params["type"] != "Document":
                status = mapping(params["response"])["status"]
                # Full Chrome probes the server root even when the page declares no icon.
                if (
                    params["type"] == "Other"
                    and status == 404
                    and mapping(params["response"])["url"]
                    in (self.origin + "/favicon.ico", self.callback + "/favicon.ico")
                ):
                    continue
                check(isinstance(status, (int, float)) and status < 400, "Broken page resource")

    def audit(self, name: str) -> None:
        self.logs()
        check(self.js("return document.querySelectorAll('h1').length===1"), "Heading")
        check(
            self.js("return devicePixelRatio===2 && Math.abs(outerWidth-innerWidth*2)<=1"),
            "Chrome did not apply 200% zoom",
        )
        check(self.js("return document.documentElement.scrollWidth<=innerWidth"), "Overflow")
        if name in self.audited:
            return
        self.audited.add(name)
        self.js("""
            window.remaining=new Set([...document.querySelectorAll(
              'a[href],button,input,textarea,select,[tabindex]')]
              .filter(e=>e.getClientRects().length && !e.matches(':disabled') && e.tabIndex>=0))
        """)
        for _ in range(60):
            if self.js("""
                const e=document.activeElement, r=e.getBoundingClientRect();
                if (r.top>=0 && r.bottom<=innerHeight && r.left>=0 && r.right<=innerWidth)
                    remaining.delete(e);
                return remaining.size===0
            """):
                break
            self.key("\ue004")
        else:
            raise AssertionError(f"Controls unreachable at 200% zoom on {name}")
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
    executable = shutil.which("lighthouse")
    if not executable:
        raise RuntimeError("Missing Lighthouse")
    folder = Path(executable).resolve().parent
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
    with (
        tempfile.TemporaryFile() as logs,
        subprocess.Popen(
            [executable, f"--port={port}", "--enable-chrome-logs"],
            stdout=subprocess.DEVNULL,
            stderr=logs,
        ) as process,
    ):
        try:
            ready(endpoint + "/status", 10)
            try:
                browser = Browser(endpoint, binary, origin, callback)
            except RuntimeError as exc:
                logs.seek(0)
                startup = logs.read(65536).lower()
                for reason in ("No usable sandbox!", "Failed to move to new namespace"):
                    if reason.lower().encode() in startup:
                        raise RuntimeError(f"{exc}. Chrome: {reason}") from None
                raise
            try:
                browser.verify_sandbox()
                yield browser
            finally:
                call(browser.url, method="DELETE")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                raise RuntimeError("ChromeDriver did not terminate") from None


def tools(directory: Path) -> tuple[Path, Path]:
    version = os.environ["CHROME_VERSION"]

    def install(tool: str) -> Path:
        path = directory / tool / f"linux-{version}" / f"{tool}-linux64" / tool
        subprocess.run(
            [
                "browsers",
                "install",
                f"{tool}@{version}",
                "--path",
                str(directory),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=240,
        )
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise RuntimeError(f"Missing executable for {tool}")
        output = subprocess.run(
            [path, "--version"], check=True, capture_output=True, text=True, timeout=10
        ).stdout
        if version not in output.split():
            raise RuntimeError(f"Expected {tool} {version}, got {output.strip()}")
        print(f"{tool} {version}", flush=True)
        return path

    return install("chrome"), install("chromedriver")


def authenticated(b: Browser) -> None:
    for _ in range(60):
        if string(b.send("url")).startswith(b.callback + "/?"):
            break
        time.sleep(0.1)
    check(
        b.js("return document.body.innerText.trim()") == "signed in", "Client did not receive code"
    )


def password_login(b: Browser, user: str, password: str) -> None:
    b.type("#username", user)
    b.type("#password", password + "\ue007")


def sign_in_with_passkey(b: Browser, options: dict[str, object], credential: object) -> None:
    # Finish tabbing before the virtual device can trigger conditional autofill.
    selector = "#authenticateWebAuthnButton"
    b.focus(selector)
    b.cdp("WebAuthn.enable")
    device = b.cdp("WebAuthn.addVirtualAuthenticator", options=options)
    b.cdp("WebAuthn.addCredential", **device, credential=credential)
    check(
        b.js("return document.activeElement.matches(arguments[0])", selector), "Lost passkey focus"
    )
    b.key("\ue007")


def flows(b: Browser, language: str, password: str) -> None:
    endpoint = f"{b.origin}/realms/{language}/protocol/openid-connect"
    auth = (
        endpoint
        + "/auth?client_id=demo&response_type=code&scope=openid&redirect_uri="
        + b.callback
        + "/&ui_locales="
        + language
    )
    logout = endpoint + "/logout?client_id=demo&post_logout_redirect_uri=" + b.callback + "/"

    def end() -> None:
        authenticated(b)
        b.visit(auth + "&prompt=none")
        authenticated(b)
        b.visit(logout)
        b.wait("#kc-logout")
        b.audit("logout")
        b.activate("#kc-logout")
        for _ in range(80):
            if string(b.send("url")).startswith(b.callback + "/"):
                break
            time.sleep(0.1)
        check(
            b.js("return document.body.innerText.trim()") == "signed out", "Logout did not return"
        )
        b.visit(auth + "&prompt=none")
        check("login_required" in string(b.send("url")), "Session survived logout")
        b.visit(auth)
        b.wait("#username")

    b.visit(auth.replace("client_id=demo", "client_id=escaped"))
    check(
        b.js("return document.querySelector('.intro p').textContent.includes('<b>Demo</b>')"),
        "Client name interpreted as markup",
    )
    b.visit(auth)
    b.wait("#password")
    check(
        string(b.js("return document.documentElement.lang")).startswith(language), "Wrong language"
    )
    check(b.js("return document.querySelectorAll('footer a').length") == 2, "Legal links")
    check(not b.js("return !!document.querySelector('#rememberMe,#kc-registration')"), "Features")
    b.audit("login")
    expected = "Continue to " if language == "en" else "Weiter zu "
    check(
        b.js("return document.querySelector('.intro p').textContent") == expected + "OpenBao",
        "Destination message",
    )
    other = "de" if language == "en" else "en"
    colors = []
    for scheme in ("light", "dark"):
        b.cdp(
            "Emulation.setEmulatedMedia",
            features=[{"name": "prefers-color-scheme", "value": scheme}],
        )
        for target in (other, language):
            b.focus("#language")
            first = b.js("return document.querySelector('#language').selectedIndex===0")
            b.key("\ue015" if first else "\ue013")
            b.wait(f'html[lang^="{target}"] .flag[data-language^="{target}"][aria-hidden=true]')
        colors.append(b.js("return getComputedStyle(document.body).backgroundColor"))
    check(colors[0] != colors[1], "Did not follow device")
    b.type("#username", "\ue004")
    check(b.js("return document.activeElement.id") == "password", "Password tab order")
    b.activate("[data-password-toggle]")
    check(b.js("return document.querySelector('#password').type") == "text", "Reveal password")
    b.activate("[data-password-toggle]")
    b.activate("#appearance")
    b.visit(auth)
    check(b.js("return document.documentElement.dataset.mode") == "light", "Saved appearance")
    b.activate("#appearance")
    b.activate("#appearance")
    password_login(b, "demo", secrets.token_urlsafe())
    b.wait("#input-error")
    b.audit("wrong password")
    check("session_code=" not in string(b.send("url")), "One-time code left in browser history")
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
    secret = string(b.js("return document.querySelector('[name=totpSecret]').value"))
    b.type("#userLabel", "Demo")
    b.type("#totp", otp(secret, time.time()))
    b.activate("#saveTOTPBtn")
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
    options: dict[str, object] = {
        "protocol": "ctap2",
        "transport": "internal",
        "hasResidentKey": True,
        "hasUserVerification": True,
        "isUserVerified": True,
        "automaticPresenceSimulation": True,
    }
    device = b.cdp("WebAuthn.addVirtualAuthenticator", options=options)
    b.activate("#registerWebAuthn")
    for _ in range(60):
        try:
            b.send("alert/accept", {})
            break
        except RuntimeError:
            time.sleep(0.1)
    authenticated(b)
    credentials = items(b.cdp("WebAuthn.getCredentials", **device)["credentials"])
    check(len(credentials) == 1, "No discoverable passkey")
    b.cdp("WebAuthn.disable")
    end()
    sign_in_with_passkey(b, options, credentials[0])
    authenticated(b)
    b.cdp("WebAuthn.disable")
    end()

    password_login(b, "profile", password)
    b.wait("#kc-update-profile-form")
    b.audit("profile")
    b.activate("#kc-update-profile-form [type=submit]")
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


def separate(b: Browser, password: str) -> None:
    auth = b.origin + "/realms/split/protocol/openid-connect/auth?client_id=demo&response_type=code"
    b.visit(auth + "&redirect_uri=" + b.callback + "/")
    b.wait("#username")
    for scheme in ("light", "dark"):
        b.cdp(
            "Emulation.setEmulatedMedia",
            features=[{"name": "prefers-color-scheme", "value": scheme}],
        )
        check(not b.js("return !!document.querySelector('.locale')"), "Unexpected locale switch")
    b.audit("username")
    check(b.js("return !!document.querySelector('#rememberMe')"), "Missing option")
    check(not b.js("return !!document.querySelector('#language,.intro p,#password')"), "Fallback")
    old = b.js("return document.querySelector('#kc-form-login').action")
    b.type("#username", "demo\ue007")
    b.wait("#password")
    b.audit("password")
    b.js("document.querySelector('#kc-form-login').action=arguments[0]", old)
    b.activate("#kc-login")
    b.wait("#loginContinueLink")
    b.audit("expired")
    b.activate("#loginContinueLink")
    b.wait("#password")
    b.type("#password", password + "\ue007")
    authenticated(b)
    b.visit(b.origin + "/realms/split/protocol/openid-connect/logout?client_id=demo")
    b.activate("#kc-logout")
    b.wait("#kc-info-message")
    b.audit("info")
    for realm_name, selector in [
        ("choice", "#kc-select-credential-form"),
        ("security", "#kc-form-webauthn"),
    ]:
        b.visit(auth.replace("/split/", f"/{realm_name}/") + "&redirect_uri=" + b.callback + "/")
        if realm_name == "choice":
            b.activate("#try-another-way")
        b.wait(selector)
        b.audit(realm_name)


def main(argv: Sequence[str] | None = None) -> int:
    argparse.ArgumentParser().parse_args(argv)
    try:
        run()
    except (
        OSError,
        ValueError,
        RuntimeError,
        AssertionError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Browser check failed: {exc}", file=sys.stderr)
        return 1
    return 0


def run() -> None:
    if os.geteuid() == 0:
        raise RuntimeError("Run Chrome as a non-root user")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", os.environ.get("CHROME_VERSION", "")):
        raise ValueError("Invalid Chrome version")
    password = secrets.token_urlsafe()
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Client) as http,
    ):
        directory = Path(tmp)
        package(ROOT, directory / "keycloak-theme.jar")
        callback = f"http://localhost:{http.server_port}"
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with server(directory, password, callback) as origin:
                binary, executable = tools(BROWSERS)
                for language in ("en", "de", "split"):
                    with driver(binary, executable, origin, callback) as b:
                        b.zoom()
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


if __name__ == "__main__":
    sys.exit(main())
