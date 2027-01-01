# SPDX-License-Identifier: Apache-2.0
import json
import os
import re
import secrets
import subprocess
import time
from collections.abc import Callable, Iterator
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


def realm(name: str, callback: str) -> dict[str, object]:
    split = name == "split"
    config: dict[str, object] = {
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
                "credentials": [{"type": "password", "value": "${THEME_TEST_PASSWORD}"}],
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


def status(url: str) -> int:
    with urlopen(url, timeout=2) as response:
        return int(response.status)


def ready(
    url: str,
    timeout: float = 180,
    request: Callable[[str], int] = status,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    deadline = clock() + timeout
    while clock() < deadline:
        try:
            if request(url) == 200:
                return
        except OSError:
            pass
        sleep(0.25)
    raise TimeoutError("Service did not become ready")


def imports(directory: Path, callback: str) -> None:
    directory.mkdir(exist_ok=True)
    for name in ("en", "de", "choice", "security", "split"):
        path = directory / f"{name}-realm.json"
        path.write_text(json.dumps(realm(name, callback)), encoding="utf-8")
        path.chmod(0o644)


def launch(
    engine: str, name: str, jar: Path, fixtures: Path, imprint: str, privacy: str
) -> list[str]:
    return [
        engine,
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
        "THEME_TEST_PASSWORD",
        "-e",
        f"IMPRINT_URL={imprint}",
        "-e",
        f"PRIVACY_URL={privacy}",
        IMAGE,
        "start-dev",
        "--import-realm",
    ]


@contextmanager
def server(
    directory: Path,
    password: str,
    callback: str,
    imprint: str = "https://example.org/legal",
    privacy: str = "https://example.org/privacy",
    engine: str = "docker",
) -> Iterator[str]:
    name = "theme-" + secrets.token_hex(6)
    fixtures = directory / "import"
    imports(fixtures, callback)
    jar = directory / "keycloak-theme.jar"
    jar.chmod(0o644)
    try:
        subprocess.run(
            launch(engine, name, jar, fixtures, imprint, privacy),
            check=True,
            env={**os.environ, "THEME_TEST_PASSWORD": password},
            timeout=300,
            stdout=subprocess.DEVNULL,
        )
        binding = subprocess.check_output([engine, "port", name, "8080/tcp"], text=True, timeout=10)
        match = re.fullmatch(r"127\.0\.0\.1:([0-9]{1,5})", binding.strip())
        if not match or not 1 <= int(match[1]) <= 65535:
            raise ValueError("Invalid container port binding")
        origin = "http://localhost:" + match[1]
        ready(origin + "/realms/split")
        yield origin
    finally:
        try:
            subprocess.run(
                [engine, "rm", "-f", name], check=True, timeout=30, stdout=subprocess.DEVNULL
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"Could not remove {name}: {exc}") from exc
