# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import browser  # noqa: E402


class BrowserTest(unittest.TestCase):
    def test_code_rollover(self):
        self.assertEqual(browser.otp("12345678901234567890", 59), "287082")
        self.assertNotEqual(browser.otp("demo", 59), browser.otp("demo", 60))

    def test_driver_cleanup_on_timeout(self):
        with (
            patch("browser.subprocess.Popen") as process,
            patch("browser.ready", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
            browser.driver(Path("browser"), Path("driver"), "http://localhost", "http://localhost"),
        ):
            self.fail()
        process.return_value.__enter__.return_value.terminate.assert_called_once()
