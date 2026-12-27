"""Reproduce the stored statistic and p of every audit before anything new runs.

The stored test compares shuffled values with the observed one exactly, so a shuffle that ties it can fall one
rounding step below and go uncounted. Ours counts such ties, so its p may exceed the stored one by a few draws.

    .venv/bin/python script/analysis/supp_tests_20261227/s01_gate.py
"""
import time

from units import REPO, UNITS, rates, tables  # noqa: I001  (units sets the import path)
from fast_test import test
from src.common.file_io import save_json
from src.compare.paired_excess_measures import excess_effect

TIES = 3
OUT = REPO / "out/main/supp_tests_20261227/gate.json"


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    rows, bad = {}, []
    for key in UNITS:
        t0 = time.time()
        target, base, stored = tables(key)
        load = time.time() - t0
        t0 = time.time()
        got = test(excess_effect(rates(target), rates(base)))
        ok = (abs(got["S"] - stored["statistic"]) < 1e-9 * max(1.0, stored["statistic"])
              and -1e-12 < got["p"] - stored["p_family_wise"] < TIES / 10001 + 1e-12)
        rows[key] = {"S": got["S"], "p": got["p"], "stored_S": stored["statistic"],
                     "stored_p": stored["p_family_wise"], "group": target.principals[got["group"]],
                     "instructions": len(target.blocks), "behaviors": len(target.axes), "match": ok}
        if not ok:
            bad.append(key)
        print(f"{key:34s} S {got['S']:.6f} / {stored['statistic']:.6f}  p {got['p']:.6f} / "
              f"{stored['p_family_wise']:.6f}  {'ok' if ok else 'MISMATCH'}  load {load:.1f}s test {time.time()-t0:.1f}s",
              flush=True)
    if bad:
        raise SystemExit(f"not reproduced: {bad}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    save_json(OUT, {"units": rows})


if __name__ == "__main__":
    main()
