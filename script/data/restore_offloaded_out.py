"""Restore files that were offloaded from ``out/`` to the private HF dataset.

Reads ``script/data/offloaded_out_manifest.tsv`` and downloads every listed
file whose local path starts with the given prefix (default: all), then checks
its SHA-256 against the manifest.

Usage:
    uv run python script/data/restore_offloaded_out.py out/main/judge_free_masked
"""

import csv
import hashlib
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO_ID = "unrulyabstractions/towards-covert-differential-treatment"
MANIFEST = Path(__file__).with_name("offloaded_out_manifest.tsv")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 22), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    prefix = sys.argv[1] if len(sys.argv) > 1 else ""
    lines = [line for line in MANIFEST.read_text().splitlines() if not line.startswith("#")]
    rows = [row for row in csv.DictReader(lines, delimiter="\t") if row["local_path"].startswith(prefix)]
    for row in rows:
        target = Path(row["local_path"])
        cached = Path(hf_hub_download(REPO_ID, row["remote_path"], repo_type="dataset"))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cached, target)
        status = "OK" if sha256_of(target) == row["sha256"] else "HASH MISMATCH"
        print(f"{status}  {target}")


if __name__ == "__main__":
    main()
