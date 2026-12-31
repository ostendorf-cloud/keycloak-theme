# SPDX-License-Identifier: Apache-2.0
import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def package(root: Path, output: Path) -> None:
    login = root / "theme/keycloak-theme/login"
    files = [root / "META-INF/keycloak-themes.json", login / "theme.properties"]
    files.extend(login.glob("*.ftl"))
    files.extend((login / "messages").glob("messages_*.properties"))
    files.extend(
        path
        for path in (login / "resources").rglob("*")
        if path.suffix in {".css", ".svg", ".js", ".woff2", ".txt"}
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w") as jar:
        for path in sorted(files, key=lambda p: p.as_posix()):
            if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"Unexpected theme path {path.name}")
            entry = ZipInfo(path.relative_to(root).as_posix())
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            jar.writestr(entry, path.read_bytes())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, default=Path("dist/keycloak-theme.jar"), nargs="?")
    package(Path(__file__).resolve().parents[1], parser.parse_args(argv).output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
