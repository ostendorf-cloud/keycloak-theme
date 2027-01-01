# SPDX-License-Identifier: Apache-2.0
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_image  # noqa: E402


def write_image(path: Path) -> None:
    with tarfile.open(path, "w") as archive:
        item = tarfile.TarInfo("keycloak-theme.jar")
        item.size = 3
        archive.addfile(item, io.BytesIO(b"jar"))


class ImageTest(unittest.TestCase):
    def test_rejects_replaced_or_extra_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image.tar"
            write_image(path)
            check_image.verify(path, b"jar")
            with self.assertRaises(ValueError):
                check_image.verify(path, b"new")
            with tarfile.open(path, "a") as archive:
                archive.addfile(tarfile.TarInfo("extra"))
            with self.assertRaises(ValueError):
                check_image.verify(path, b"jar")

    def test_build(self) -> None:
        self.assertEqual(
            check_image.export_command("docker", Path("image.tar"), "abc", None),
            [
                "docker",
                "buildx",
                "build",
                "-f",
                "build/keycloak-theme/Containerfile",
                "--build-arg",
                "REVISION=abc",
                "--output",
                "type=tar,dest=image.tar",
                ".",
            ],
        )

    def test_release(self) -> None:
        image = "ghcr.io/ostendorf-cloud/keycloak-theme@sha256:" + "a" * 64
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("check_image.subprocess.run") as run,
            patch("check_image.subprocess.check_output", return_value="abc\n") as inspect,
            patch("check_image.verify") as verify,
        ):
            root = Path(tmp)
            asset = root / "asset"
            asset.write_bytes(b"jar")
            archive = root / "image.tar"
            verify.side_effect = lambda *_: archive.touch()
            check_image.check_images(root, "abc", image, asset)
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(run.call_count, 4)
            for i, platform in enumerate(("linux/amd64", "linux/arm64")):
                pull, export = run.call_args_list[2 * i : 2 * i + 2]
                self.assertEqual(pull.args[0], ["docker", "pull", "--platform", platform, image])
                self.assertIn(platform, inspect.call_args_list[i].args[0])
                self.assertEqual(
                    export.args[0],
                    [
                        "docker",
                        "buildx",
                        "build",
                        "--platform",
                        platform,
                        "--output",
                        f"type=tar,dest={archive}",
                        "-",
                    ],
                )
                self.assertEqual(export.kwargs["input"], f"FROM {image}\n")
            inspect.return_value = "different"
            with self.assertRaisesRegex(ValueError, "revision"):
                check_image.check_images(root, "abc", image, asset)

    def test_release_retry_after_main_advances(self) -> None:
        release = "a" * 40
        checkout = "b" * 40
        image = "ghcr.io/ostendorf-cloud/keycloak-theme@sha256:" + "c" * 64

        def export(command: list[str], **_kwargs: object) -> None:
            if command[1] == "buildx":
                path = Path(command[-2].removeprefix("type=tar,dest="))
                write_image(path)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("check_image.subprocess.run", side_effect=export),
            patch("check_image.subprocess.check_output") as output,
            patch("sys.stderr", new_callable=io.StringIO) as errors,
        ):
            asset = Path(tmp) / "asset"
            asset.write_bytes(b"jar")
            args = ["--published", image, "--asset", str(asset)]
            labels = {"linux/amd64": release, "linux/arm64": release}

            def revision(command: list[str], **_kwargs: object) -> str:
                if command[0] == "git":
                    return checkout
                return labels[command[command.index("--platform") + 1]]

            output.side_effect = revision
            for mismatch in (None, "linux/amd64", "linux/arm64"):
                with self.subTest(mismatch=mismatch):
                    if mismatch:
                        labels[mismatch] = checkout
                    status = check_image.main([*args, "--release-sha", release])
                    self.assertEqual(status, int(mismatch is not None))
                    if mismatch:
                        self.assertIn(mismatch, errors.getvalue())
                        labels[mismatch] = release
            output.reset_mock()
            self.assertEqual(check_image.main(args), 1)
            self.assertEqual(check_image.main([*args, "--release-sha", release[:7]]), 1)
            output.assert_not_called()

    def test_local_build_uses_checkout(self) -> None:
        checkout = "b" * 40
        with (
            patch("check_image.subprocess.check_output", return_value=checkout + "\n"),
            patch("check_image.check_images") as check,
        ):
            self.assertEqual(check_image.main([]), 0)
            self.assertEqual(check.call_args.args[1:], (checkout, None, None))
