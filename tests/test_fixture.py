# SPDX-License-Identifier: Apache-2.0
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fixture  # noqa: E402


class FixtureTest(unittest.TestCase):
    def test_timeout(self):
        with (
            patch("fixture.time.monotonic", side_effect=[0, 0, 3]),
            patch("fixture.time.sleep"),
            patch("fixture.urlopen", side_effect=OSError),
            self.assertRaises(TimeoutError),
        ):
            fixture.ready("http://localhost", 1)

    def test_cleanup_after_readiness_failure(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("fixture.subprocess.run") as run,
            patch("fixture.subprocess.check_output", return_value="127.0.0.1:8080"),
            patch("fixture.ready", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
        ):
            root = Path(tmp)
            (root / "keycloak-theme.jar").touch()
            with fixture.server(root, "test", "http://localhost"):
                self.fail()
        launch, cleanup = run.call_args_list
        self.assertIn(fixture.IMAGE, launch.args[0])
        self.assertIn(
            f"{root}/keycloak-theme.jar:/opt/keycloak/providers/keycloak-theme.jar:ro",
            launch.args[0],
        )
        self.assertEqual(cleanup.args[0], ["docker", "rm", "-f", launch.args[0][5]])
