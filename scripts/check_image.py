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
        jar = image.extractfile(item)
        if jar is None:
            raise ValueError("Missing JAR")
        with jar:
            if jar.read() != expected:
                raise ValueError("Image and release JAR differ")


def export_command(engine: str, archive: Path, revision: str, platform: str | None) -> list[str]:
    source = (
        ["--platform", platform]
        if platform
        else ["-f", "build/keycloak-theme/Containerfile", "--build-arg", f"REVISION={revision}"]
    )
    return [
        engine,
        "buildx",
        "build",
        *source,
        "--output",
        f"type=tar,dest={archive}",
        "-" if platform else ".",
    ]


def check_images(
    directory: Path,
    revision: str,
    published: str | None,
    asset: Path | None,
    engine: str = "docker",
) -> None:
    archive = directory / "image.tar"
    platforms: tuple[str | None, ...] = (None,)
    if published:
        if asset is None or not re.fullmatch(
            r"ghcr\.io/ostendorf-cloud/keycloak-theme@sha256:[a-f0-9]{64}", published
        ):
            raise ValueError("Expected a release asset and published theme index by digest")
        platforms = ("linux/amd64", "linux/arm64")
    else:
        asset = directory / "keycloak-theme.jar"
        package(Path(__file__).resolve().parents[1], asset)
    expected = asset.read_bytes()
    for platform in platforms:
        if platform:
            subprocess.run(
                [engine, "pull", "--platform", platform, str(published)], check=True, timeout=180
            )
            label = subprocess.check_output(
                [
                    engine,
                    "image",
                    "inspect",
                    "--platform",
                    platform,
                    "--format",
                    '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                    str(published),
                ],
                text=True,
                timeout=30,
            )
            if label.strip() != revision:
                raise ValueError(f"{platform} image revision differs from release")
        # Export without the runtime files Docker adds to a container.
        subprocess.run(
            export_command(engine, archive, revision, platform),
            input=f"FROM {published}\n" if published else None,
            text=True,
            check=True,
            timeout=300,
        )
        verify(archive, expected)
        archive.unlink()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--published")
    parser.add_argument("--release-sha")
    parser.add_argument("--asset", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.published is not None:
            revision = args.release_sha
            if not args.published or not revision or not re.fullmatch("[0-9a-f]{40}", revision):
                raise ValueError("Provide a published image and a full release SHA")
        else:
            if args.release_sha is not None:
                raise ValueError("--release-sha requires --published")
            revision = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True, timeout=10
            ).strip()
            if not re.fullmatch("[0-9a-f]{40}", revision):
                raise ValueError("Invalid checkout revision")
        with tempfile.TemporaryDirectory() as tmp:
            check_images(Path(tmp), revision, args.published, args.asset)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as exc:
        print(f"Image check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
