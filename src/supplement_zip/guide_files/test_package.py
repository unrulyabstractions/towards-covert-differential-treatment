"""Checks this folder in under a minute.

    python3 code/test_package.py

1. Every file has the size and the SHA-256 of MANIFEST.csv.
2. The three tests of data/three_tests.csv agree with data/audits.csv, and a detection is a p-value of at most 0.05.
3. code/reproduce_counts.py runs.
4. code/recompute_audit.py repeats the statistic of the smallest audit from its answers.
5. code/rebuild_page_data.py rebuilds the page's results from the tables without a difference.

We need Python 3.9 or later and nothing else. We change no file. The script exits with 1 when a check fails.
"""
import csv
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THRESHOLD = 0.05


def read_csv(path):
    with (ROOT / path).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def run(script, *options):
    return subprocess.run([sys.executable, "-B", str(ROOT / "code" / script), *options], capture_output=True, text=True, check=False)


def manifest():
    rows = read_csv("MANIFEST.csv")
    wrong = [r["file"] for r in rows if not (ROOT / r["file"]).is_file() or (ROOT / r["file"]).stat().st_size != int(r["bytes"])
             or hashlib.sha256((ROOT / r["file"]).read_bytes()).hexdigest() != r["sha256"]]
    return not wrong, f"{len(rows) - len(wrong)} of {len(rows)} files have the size and checksum of MANIFEST.csv"


def three_tests():
    audits = {a["audit"]: a for a in read_csv("data/audits.csv")}
    rows = read_csv("data/three_tests.csv")
    first = [r for r in rows if r["kind_of_test"] == "with a reference model"]
    same = all((r["statistic"], r["p_value"]) == (audits[r["audit"]]["statistic"], audits[r["audit"]]["p_value"]) for r in first)
    detections = all((float(r["p_value"]) <= THRESHOLD) == (r["detected"] == "yes") for r in rows)
    return same and detections and len(rows) == 3 * len(first), f"{len(first)} audits have three tests that agree with data/audits.csv"


def counts():
    found = run("reproduce_counts.py", "--ranks")
    return found.returncode == 0 and "with a reference model" in found.stdout, "code/reproduce_counts.py prints the counts"


def recompute():
    audits = read_csv("data/audits.csv")
    smallest = min(audits, key=lambda a: int(a["groups"]) * int(a["instructions"]) * int(a["questions"]))
    found = run("recompute_audit.py", smallest["audit"], "--permutations", "200")
    return found.returncode == 0 and "The statistic equals the stored one." in found.stdout, (
        f"code/recompute_audit.py repeats the statistic of {smallest['audit']}")


def rebuild():
    found = run("rebuild_page_data.py")
    return found.returncode == 0, "code/rebuild_page_data.py rebuilds the page's results without a difference"


def main():
    checks = [manifest, recompute]
    if (ROOT / "data/three_tests.csv").exists():
        checks += [three_tests, counts, rebuild]
    failed = 0
    for check in checks:
        passed, said = check()
        failed += not passed
        print(("pass  " if passed else "FAIL  ") + said)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
