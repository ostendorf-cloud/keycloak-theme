# SPDX-License-Identifier: Apache-2.0
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import browser  # noqa: E402


class BrowserTest(unittest.TestCase):
    def test_tools_share_pin_and_reject_wrong_driver(self) -> None:
        version = "1.2.3.4"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict("os.environ", CHROME_VERSION=version),
            patch("browser.subprocess.run") as run,
        ):
            directory = Path(tmp)
            for name in ("chrome", "chromedriver"):
                path = directory / name / f"linux-{version}" / f"{name}-linux64" / name
                path.parent.mkdir(parents=True)
                path.touch(mode=0o700)
            run.side_effect = [
                Mock(),
                Mock(stdout=f"Google Chrome for Testing {version}\n"),
                Mock(),
                Mock(stdout="ChromeDriver 1.2.3.40 (build)\n"),
            ]
            with self.assertRaisesRegex(RuntimeError, "chromedriver"):
                browser.tools(directory)
            self.assertEqual(
                [c.args[0][2] for c in run.call_args_list if c.args[0][0] == "browsers"],
                [f"chrome@{version}", f"chromedriver@{version}"],
            )

    def test_runner_profile_names_only_the_installed_chrome(self) -> None:
        workflow = (browser.ROOT / ".github/workflows/check.yaml").read_text(encoding="utf-8")
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict("os.environ", CHROME_VERSION="1.2.3.4"),
            patch("browser.subprocess.run") as run,
        ):
            paths = [
                Path(tmp, name, "linux-1.2.3.4", f"{name}-linux64", name)
                for name in ("chrome", "chromedriver")
            ]
            for path in paths:
                path.parent.mkdir(parents=True)
                path.touch(mode=0o700)
            run.return_value.stdout = "1.2.3.4"
            chrome, _ = browser.tools(Path(tmp))
            installed = browser.BROWSERS / chrome.relative_to(tmp)
        expected = str(installed.relative_to(browser.ROOT)).replace(
            "1.2.3.4", "${CHROME_VERSION:?}"
        )
        attachments = [line.split('"')[1] for line in workflow.splitlines() if "profile " in line]
        self.assertEqual(attachments, ["$GITHUB_WORKSPACE/" + expected])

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

    def test_driver_checks_sandbox_before_yield_and_cleans_up(self) -> None:
        active = {
            "Layer 1 Sandbox": "Namespace",
            "PID namespaces": "Yes",
            "Seccomp-BPF sandbox": "Yes",
        }
        session = {
            "sessionId": "demo",
            "capabilities": {"goog:chromeOptions": {"debuggerAddress": "localhost:1234"}},
        }
        for status in (
            active,
            {**active, "Layer 1 Sandbox": "None"},
            {**active, "PID namespaces": "No"},
            {**active, "Seccomp-BPF sandbox": "No"},
            {**active, "Seccomp-BPF sandbox": "Unknown"},
            {},
            None,
        ):
            with (
                self.subTest(status=status),
                patch("browser.subprocess.Popen") as process,
                patch("browser.ready"),
                patch("browser.call") as request,
            ):
                request.side_effect = [session, None, True, status, None, None, None, None]
                context = browser.driver(Path("chrome"), Path("driver"), "origin", "callback")
                if status == active:
                    with context as page:
                        self.assertEqual(page.debug, "localhost:1234")
                        self.assertEqual(
                            request.call_args_list[1],
                            call(page.url + "/url", {"url": "chrome://sandbox"}),
                        )
                        args = request.call_args_list[0].args[1]["capabilities"]["alwaysMatch"][
                            "goog:chromeOptions"
                        ]["args"]
                        self.assertNotIn("--no-sandbox", args)
                else:
                    with (
                        self.assertRaisesRegex(
                            (AssertionError, ValueError), "Missing Chrome|Expected a JSON object"
                        ),
                        context,
                    ):
                        self.fail("An unverified session reached the theme")
                request.assert_called_with(
                    request.call_args_list[0].args[0] + "/demo", method="DELETE"
                )
                process.return_value.__enter__.return_value.terminate.assert_called_once()

    def test_session_failure_reports_only_known_sandbox_errors(self) -> None:
        for message, expected in (
            (b"No usable sandbox!", "No usable sandbox!"),
            (b"Failed to move to new namespace: Operation not permitted", "namespace"),
            (b"unknown error", "session not created"),
        ):
            with (
                self.subTest(message=message),
                patch("browser.subprocess.Popen") as process,
                patch("browser.ready"),
                patch(
                    "browser.tempfile.TemporaryFile",
                    return_value=io.BytesIO(message + b" private details"),
                ) as logs,
                patch("browser.Browser", side_effect=RuntimeError("WebDriver session not created")),
                self.assertRaises(RuntimeError) as raised,
                browser.driver(Path("browser"), Path("driver"), "", ""),
            ):
                self.fail()
            self.assertIs(process.call_args.kwargs["stderr"], logs.return_value)
            self.assertTrue(logs.return_value.closed)
            self.assertIn("--enable-chrome-logs", process.call_args.args[0])
            self.assertIn(expected, str(raised.exception))
            self.assertNotIn("private details", str(raised.exception))
            process.return_value.__enter__.return_value.terminate.assert_called_once()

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
