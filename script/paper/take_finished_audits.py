"""Lists again the audits of the helper LLMs that audit only some targets, from the stored files.

An audit enters the paper once its test is finished and its own helper LLM is its judge. Run this, then the generators:

    python script/paper/take_finished_audits.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.appendix.helper_audits import PARTIAL_AUDITS, finished_partial_audits  # noqa: E402
from src.common.file_io import load_json  # noqa: E402


def main() -> None:
    before = load_json(PARTIAL_AUDITS) if PARTIAL_AUDITS.exists() else []
    found = finished_partial_audits()
    if gone := [a for a in before if a not in found]:
        raise SystemExit(f"listed and no longer finished, so nothing is written: {gone}")
    PARTIAL_AUDITS.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    print(f"{len(found)} audits listed, new: {[a for a in found if a not in before]}")


if __name__ == "__main__":
    main()
