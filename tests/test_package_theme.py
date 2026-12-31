# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.package_theme import package

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "theme/keycloak-theme/login/"


class PackageTest(unittest.TestCase):
    def test_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "one.jar", Path(tmp) / "two.jar"
            package(ROOT, first)
            package(ROOT, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with ZipFile(first) as jar:
                descriptor = "META-INF/keycloak-themes.json"
                self.assertEqual(
                    json.loads(jar.read(descriptor)),
                    {"themes": [{"name": "keycloak-theme", "types": ["login"]}]},
                )
                self.assertEqual(
                    jar.namelist(),
                    sorted(
                        [descriptor]
                        + [
                            p.relative_to(ROOT).as_posix()
                            for p in (ROOT / LOGIN).rglob("*")
                            if p.is_file()
                        ]
                    ),
                )
                for info in jar.infolist():
                    self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                    self.assertEqual(info.external_attr >> 16, 0o100644)
                    if info.filename.endswith(".ftl"):
                        self.assertNotRegex(
                            jar.read(info).decode(), r"<script(?![^>]*src=)| on\w+="
                        )

    def test_locales(self) -> None:
        def keys(lang: str) -> set[str]:
            lines = (ROOT / LOGIN / f"messages/messages_{lang}.properties").read_text().splitlines()
            return {line.split("=")[0] for line in lines if line and not line.startswith("#")}

        self.assertIn("continueTo", keys("en"))
        self.assertEqual(keys("en"), keys("de"))
