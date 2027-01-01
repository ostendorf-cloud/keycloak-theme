# SPDX-License-Identifier: Apache-2.0
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fixture  # noqa: E402


class FixtureTest(unittest.TestCase):
    def test_readme_install_version_matches_image(self) -> None:
        readme = Path(__file__).resolve().parents[1] / "README.md"
        version = fixture.IMAGE.rsplit(":", 1)[1]
        self.assertIn(
            f"## 📦 Install on Keycloak {version}", readme.read_text(encoding="utf-8").splitlines()
        )

    def test_import_uses_environment_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            fixture.imports(directory, "http://localhost")
            for name in ("en", "de", "split", "choice", "security"):
                config = json.loads((directory / f"{name}-realm.json").read_text(encoding="utf-8"))
                for user in config["users"]:
                    self.assertEqual(user["credentials"][0]["value"], "${THEME_TEST_PASSWORD}")

    def test_timeout(self) -> None:
        sleep = Mock()
        with self.assertRaises(TimeoutError):
            fixture.ready(
                "http://localhost", 1, Mock(side_effect=OSError), Mock(side_effect=[0, 0, 3]), sleep
            )
        sleep.assert_called_once_with(0.25)

    def test_ready_only_on_success(self) -> None:
        request = Mock(side_effect=[503, 200])
        sleep = Mock()
        url = "http://localhost:3001/realms/split"
        fixture.ready(url, 1, request, Mock(return_value=0), sleep)
        self.assertEqual(request.call_args_list, [call(url), call(url)])
        sleep.assert_called_once_with(0.25)

    def test_cleanup_after_readiness_failure(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("fixture.subprocess.run") as run,
            patch("fixture.subprocess.check_output", return_value="127.0.0.1:3001") as port,
            patch("fixture.ready", side_effect=TimeoutError) as ready,
            self.assertRaises(TimeoutError),
        ):
            root = Path(tmp)
            (root / "keycloak-theme.jar").touch()
            with fixture.server(root, "test", "http://localhost"):
                self.fail()
        launch, cleanup = run.call_args_list
        self.assertEqual(launch.kwargs["env"]["THEME_TEST_PASSWORD"], "test")
        name = launch.args[0][5]
        self.assertEqual(
            launch.args[0],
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
                f"{root}/keycloak-theme.jar:/opt/keycloak/providers/keycloak-theme.jar:ro",
                "-v",
                f"{root}/import:/opt/keycloak/data/import:ro",
                "-e",
                "THEME_TEST_PASSWORD",
                "-e",
                "IMPRINT_URL=https://example.org/legal",
                "-e",
                "PRIVACY_URL=https://example.org/privacy",
                fixture.IMAGE,
                "start-dev",
                "--import-realm",
            ],
        )
        port.assert_called_once_with(["docker", "port", name, "8080/tcp"], text=True, timeout=10)
        ready.assert_called_once_with("http://localhost:3001/realms/split")
        self.assertEqual(cleanup.args[0], ["docker", "rm", "-f", name])
        self.assertTrue(cleanup.kwargs["check"])

    def test_cleanup_failure(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch(
                "fixture.subprocess.run", side_effect=[None, subprocess.TimeoutExpired("rm", 30)]
            ),
            patch("fixture.subprocess.check_output", return_value="invalid"),
            self.assertRaisesRegex(RuntimeError, "Could not remove"),
        ):
            root = Path(tmp)
            (root / "keycloak-theme.jar").touch()
            with fixture.server(root, "test", "http://localhost"):
                self.fail()
