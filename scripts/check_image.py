# SPDX-License-Identifier: Apache-2.0
import argparse
import re
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path

from package_theme import package


def verify(archive: Path, expected: bytes) -> None:
    with tarfile.open(archive) as image:
        files = [item for item in image if not item.isdir()]
        if len(files) != 1 or files[0].name.removeprefix("./") != "keycloak-theme.jar":
            raise ValueError("Expected only the theme JAR")
        item = files[0]
        if not item.isfile() or not item.mode & 4:
            raise ValueError("JAR must be a readable regular file")
        with image.extractfile(item) as jar:
            if jar.read() != expected:
                raise ValueError("Image and release JAR differ")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--published")
    parser.add_argument("--asset", type=Path)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "image.tar"
        if args.published:
            if not args.asset:
                parser.error("--published requires --asset")
            if not re.fullmatch(
                r"ghcr.io/ostendorf-cloud/keycloak-theme@sha256:[a-f0-9]{64}", args.published
            ):
                parser.error("Expected a published theme index by digest")
            for platform in ("linux/amd64", "linux/arm64"):
                # Export the filesystem without the runtime files Docker adds to a container.
                subprocess.run(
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
                    input=f"FROM {args.published}\n",
                    text=True,
                    check=True,
                )
                verify(archive, args.asset.read_bytes())
                archive.unlink()
        else:
            jar = Path(tmp) / "keycloak-theme.jar"
            package(Path(__file__).resolve().parents[1], jar)
            subprocess.run(
                [
                    "docker",
                    "buildx",
                    "build",
                    "-f",
                    "build/keycloak-theme/Containerfile",
                    "--output",
                    f"type=tar,dest={archive}",
                    ".",
                ],
                check=True,
            )
            verify(archive, jar.read_bytes())
    return 0


if __name__ == "__main__":
    sys.exit(main())
