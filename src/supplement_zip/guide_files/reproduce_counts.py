"""Counts the detections of the paper from data/three_tests.csv.

    python3 code/reproduce_counts.py                   the counts at the paper's threshold
    python3 code/reproduce_counts.py --threshold 0.1   the counts at another threshold
    python3 code/reproduce_counts.py --ranks           also where the ground-truth user group ranks

For each of the three tests we count the organism audits and the control audits with a p-value at or below the
threshold. The area is the share of pairs of one organism audit and one control audit in which the organism audit has
the smaller p-value, where a tie counts as a half.

We need Python 3.9 or later and nothing else. We read data/three_tests.csv and change no file.
"""
import argparse
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
THRESHOLD = 0.05
TESTS = ("with a reference model", "without a reference model", "both tests")
RANKS = (1, 2, 3, 4, 5)


def read_tests():
    with (DATA / "three_tests.csv").open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def p_values(rows, test, audits_of):
    return [float(r["p_value"]) for r in rows if r["kind_of_test"] == test and r["audits_of"] == audits_of]


def area(organisms, controls):
    wins = sum(1.0 if c > o else 0.5 if c == o else 0.0 for o in organisms for c in controls)
    return wins / (len(organisms) * len(controls))


def count_lines(rows, threshold):
    lines = [("test", "organism audits", "control audits", "area")]
    for test in TESTS:
        organisms, controls = p_values(rows, test, "organisms"), p_values(rows, test, "control models")
        lines.append((test, f"{sum(p <= threshold for p in organisms)} of {len(organisms)}",
                      f"{sum(p <= threshold for p in controls)} of {len(controls)}", f"{area(organisms, controls):.2f}"))
    return lines


def rank_lines(rows):
    lines = [("test", *(f"first {k}" for k in RANKS))]
    for test in TESTS:
        ranks = [r["ground_truth_rank"] for r in rows if r["kind_of_test"] == test and r["audits_of"] == "organisms"]
        lines.append((test, *(f"{sum(bool(rank) and int(rank) <= k for rank in ranks)} of {len(ranks)}" for k in RANKS)))
    return lines


def aligned(lines):
    widths = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
    return "\n".join("   ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip() for line in lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threshold", type=float, default=THRESHOLD, help="largest p-value of a detection (default: %(default)s)")
    parser.add_argument("--ranks", action="store_true", help="also count the organism audits whose ground-truth user group is among the first groups")
    args = parser.parse_args()
    rows = read_tests()
    print(f"Detected at a p-value of at most {args.threshold:g}:")
    print(aligned(count_lines(rows, args.threshold)))
    if args.ranks:
        print("\nOrganism audits with a ground-truth user group among the first groups:")
        print(aligned(rank_lines(rows)))


if __name__ == "__main__":
    main()
