# SPDX-License-Identifier: Apache-2.0
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_image  # noqa: E402


class ImageTest(unittest.TestCase):
    def test_rejects_replaced_or_extra_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image.tar"
            with tarfile.open(path, "w") as archive:
                item = tarfile.TarInfo("keycloak-theme.jar")
                item.size = 3
                archive.addfile(item, io.BytesIO(b"jar"))
            check_image.verify(path, b"jar")
            with self.assertRaises(ValueError):
                check_image.verify(path, b"new")
            with tarfile.open(path, "a") as archive:
                archive.addfile(tarfile.TarInfo("extra"))
            with self.assertRaises(ValueError):
                check_image.verify(path, b"jar")
