# SPDX-License-Identifier: Apache-2.0
import json
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

IMAGE = "quay.io/keycloak/keycloak:26.7.4"
CSP = "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'"
ACTIONS = {
    "demo": [],
    "otp": ["CONFIGURE_TOTP"],
    "key": ["webauthn-register-passwordless"],
    "profile": ["UPDATE_PROFILE"],
    "change": ["UPDATE_PASSWORD"],
}


def realm(name: str, password: str, callback: str) -> dict:
    split = name == "split"
    config = {
        "realm": name,
        "enabled": True,
        "loginTheme": "keycloak-theme",
        "internationalizationEnabled": True,
        "supportedLocales": ["en"] if split else ["de", "en"],
        "defaultLocale": "en",
        "webAuthnPolicyPasswordlessPasskeysEnabled": not split,
        "webAuthnPolicyPasswordlessResidentKey": "required",
        "registrationAllowed": split,
        "resetPasswordAllowed": split,
        "rememberMe": split,
        "browserSecurityHeaders": {"contentSecurityPolicy": CSP},
        "clients": [
            {
                "clientId": "demo",
                "name": "" if split else "OpenBao",
                "publicClient": True,
                "redirectUris": [callback + "/*"],
                "attributes": {"post.logout.redirect.uris": "+"},
            },
            {
                "clientId": "escaped",
                "name": "<b>Demo</b>",
                "publicClient": True,
                "redirectUris": [callback + "/*"],
            },
        ],
        "users": [
            {
                "username": user,
                "enabled": True,
                "email": user + "@example.org",
                "emailVerified": True,
                "firstName": "Demo",
                "lastName": "Test",
                "credentials": [{"type": "password", "value": password}],
                "requiredActions": actions,
            }
            for user, actions in ACTIONS.items()
        ],
    }
    if name in ("choice", "security"):
        providers = ["webauthn-authenticator-passwordless"]
        if name == "choice":
            providers.append("auth-username-password-form")
        config.update(
            browserFlow="methods",
            authenticationFlows=[
                {
                    "alias": "methods",
                    "providerId": "basic-flow",
                    "topLevel": True,
                    "builtIn": False,
                    "authenticationExecutions": [
                        {
                            "authenticator": provider,
                            "requirement": "ALTERNATIVE",
                            "priority": index,
                            "authenticatorFlow": False,
                        }
                        for index, provider in enumerate(providers, 1)
                    ],
                }
            ],
        )
    if split:
        config.update(
            browserFlow="separate",
            authenticationFlows=[
                {
                    "alias": "separate",
                    "providerId": "basic-flow",
                    "topLevel": True,
                    "builtIn": False,
                    "authenticationExecutions": [
                        {
                            "authenticator": "auth-" + field + "-form",
                            "requirement": "REQUIRED",
                            "priority": index,
                            "authenticatorFlow": False,
                        }
                        for index, field in enumerate(["username", "password"], 1)
                    ],
                }
            ],
        )
    else:
        config["displayName"] = "accounts.example.org"
    return config


def ready(url: str, timeout: float = 180) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.25)
    raise TimeoutError("Service did not become ready")


def imports(directory: Path, password: str, callback: str) -> None:
    directory.mkdir(exist_ok=True)
    for name in ("en", "de", "choice", "security", "split"):
        path = directory / f"{name}-realm.json"
        path.write_text(json.dumps(realm(name, password, callback)), encoding="utf-8")
        path.chmod(0o644)


@contextmanager
def server(
    directory: Path,
    password: str,
    callback: str,
    imprint: str = "https://example.org/legal",
    privacy: str = "https://example.org/privacy",
) -> Iterator[str]:
    name = "theme-" + secrets.token_hex(6)
    fixtures = directory / "import"
    imports(fixtures, password, callback)
    jar = directory / "keycloak-theme.jar"
    jar.chmod(0o644)
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                name,
                "-p",
                "127.0.0.1::8080",
                "-v",
                f"{jar}:/opt/keycloak/providers/keycloak-theme.jar:ro",
                "-v",
                f"{fixtures}:/opt/keycloak/data/import:ro",
                "-e",
                f"IMPRINT_URL={imprint}",
                "-e",
                f"PRIVACY_URL={privacy}",
                IMAGE,
                "start-dev",
                "--import-realm",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        port = (
            subprocess.check_output(["docker", "port", name, "8080/tcp"], text=True)
            .strip()
            .split(":")[-1]
        )
        origin = "http://localhost:" + port
        ready(origin + "/realms/split")
        yield origin
    finally:
        subprocess.run(["docker", "rm", "-f", name], check=False, stdout=subprocess.DEVNULL)
