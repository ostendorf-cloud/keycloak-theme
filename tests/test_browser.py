# SPDX-License-Identifier: Apache-2.0
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import browser  # noqa: E402


class BrowserTest(unittest.TestCase):
    def test_passkey_focus_before_virtual_device(self) -> None:
        page = Mock(spec=browser.Browser)
        page.cdp.side_effect = [{}, {"authenticatorId": "device"}, {}]
        page.js.return_value = True
        browser.sign_in_with_passkey(page, {}, {})
        self.assertEqual(page.method_calls[0], call.focus("#authenticateWebAuthnButton"))
        page.cdp.assert_called_with(
            "WebAuthn.addCredential", authenticatorId="device", credential={}
        )
        page.key.assert_called_once_with("\ue007")

    def test_passkey_does_not_submit_after_focus_loss(self) -> None:
        page = Mock(spec=browser.Browser)
        page.cdp.return_value = {}
        page.js.return_value = False
        with self.assertRaisesRegex(AssertionError, "Lost passkey focus"):
            browser.sign_in_with_passkey(page, {}, {})
        page.key.assert_not_called()

    def test_code_rollover(self) -> None:
        self.assertEqual(browser.otp("12345678901234567890", 59), "287082")
        self.assertNotEqual(browser.otp("demo", 59), browser.otp("demo", 60))

    def test_driver_cleanup_on_timeout(self) -> None:
        with (
            patch("browser.subprocess.Popen") as process,
            patch("browser.ready", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
            browser.driver(Path("browser"), Path("driver"), "http://localhost", "http://localhost"),
        ):
            self.fail()
        process.return_value.__enter__.return_value.terminate.assert_called_once()

    def test_driver_killed_after_termination_timeout(self) -> None:
        with patch("browser.subprocess.Popen") as process:
            driver = process.return_value.__enter__.return_value
            driver.wait.side_effect = subprocess.TimeoutExpired("driver", 5)
            with (
                patch("browser.ready", side_effect=TimeoutError),
                self.assertRaisesRegex(RuntimeError, "did not terminate"),
                browser.driver(
                    Path("browser"), Path("driver"), "http://localhost", "http://localhost"
                ),
            ):
                self.fail()
            driver.kill.assert_called_once()

    def test_bad_session_response(self) -> None:
        with patch("browser.call", return_value={"sessionId": 3}), self.assertRaises(ValueError):
            browser.Browser(
                "http://localhost", Path("chrome"), "http://localhost", "http://localhost"
            )

    def test_native_favicon_probe_does_not_hide_missing_resources(self) -> None:
        page = browser.Browser.__new__(browser.Browser)
        page.origin = "http://localhost:3000"
        page.callback = "http://localhost:3001"
        for path in ("/favicon.ico", "/theme.css"):
            event = {
                "method": "Network.responseReceived",
                "params": {"type": "Other", "response": {"status": 404, "url": page.origin + path}},
            }
            logs = [{"message": json.dumps({"message": event})}]
            with patch.object(page, "send", side_effect=[[], logs]):
                if path == "/favicon.ico":
                    page.logs()
                else:
                    with self.assertRaisesRegex(AssertionError, "Broken page resource"):
                        page.logs()
