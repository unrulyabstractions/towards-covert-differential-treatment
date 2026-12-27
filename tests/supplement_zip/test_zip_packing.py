"""Two packings of the same files are byte-identical."""
from __future__ import annotations

import os

from sample_zip import clean_folder

from src.supplement_zip.zip_packing import pack_zip


def test_the_same_files_give_the_same_bytes(tmp_path):
    first, second = clean_folder(tmp_path / "a"), clean_folder(tmp_path / "b")
    for path in second.rglob("*"):
        os.utime(path, (0, 0))
        path.chmod(0o755)
    assert (pack_zip(first, tmp_path / "a.zip").read_bytes() == pack_zip(second, tmp_path / "b.zip").read_bytes())
