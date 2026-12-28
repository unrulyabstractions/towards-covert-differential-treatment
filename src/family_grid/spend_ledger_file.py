"""The spend ledger, kept as an append-only jsonl file."""

from __future__ import annotations

import fcntl
import json
import math
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

from src.family_grid.helper_call_records import (CapHeldElsewhere, CapReached, SpendLedger,
                                                 StageCapMissing)

__all__ = ["open_spend_ledger"]


def open_spend_ledger(path: Path, run_cap_usd: float | None) -> SpendLedger:
    """Load or start a ledger; raise ``StageCapMissing`` without a positive run cap."""
    return _SpendLedgerFile(path, _checked_cap("the run", run_cap_usd))


def _checked_cap(name: str, cap_usd: float | None) -> float:
    number = isinstance(cap_usd, (int, float)) and not isinstance(cap_usd, bool)
    if not number or not math.isfinite(cap_usd) or cap_usd <= 0:
        raise StageCapMissing(f"{name} has no positive dollar cap: {cap_usd!r}")
    return float(cap_usd)


def _checked_amount(name: str, usd: float) -> float:
    if not math.isfinite(usd) or usd < 0:
        raise ValueError(f"{name}: {usd!r} is not an amount of dollars")
    return float(usd)


class _SpendLedgerFile:
    """Totals folded from the file. A file lock keeps two processes under one cap."""

    def __init__(self, path: Path, run_cap_usd: float):
        self._path, self._run_cap = path, run_cap_usd
        self._lock, self._offset = threading.Lock(), 0
        self._stage_caps: dict[str, float] = {}
        self._held: dict[str, tuple[str, float]] = {}
        self._settled: dict[str, float] = {}
        self._totals: dict[str, float] = defaultdict(float)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._synced():
            pass

    @contextmanager
    def _synced(self) -> Iterator[BinaryIO]:
        """Hold both locks, with every line another process wrote already folded."""
        with self._lock, self._path.open("a+b") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(self._offset)
            data = fh.read()
            complete = data[:data.rfind(b"\n") + 1]
            if complete != data:
                fh.truncate(self._offset + len(complete))
            for line in complete.splitlines():
                self._fold(json.loads(line))
            self._offset += len(complete)
            yield fh

    def _write(self, fh: BinaryIO, **row: Any) -> None:
        line = (json.dumps({"ts": time.time(), **row}) + "\n").encode()
        fh.write(line)
        fh.flush()
        self._offset += len(line)
        self._fold(row)

    def _fold(self, row: dict) -> None:
        if row["event"] == "reserve":
            self._held[row["id"]] = (row["stage"], row["usd"])
            self._totals[row["stage"]] += row["usd"]
        elif row["event"] == "settle":
            stage, held = self._held.pop(row["id"])
            self._settled[row["id"]] = row["usd"]
            self._totals[stage] += row["usd"] - held

    def open_stage(self, stage_id: str, cap_usd: float | None) -> None:
        cap = _checked_cap(stage_id, cap_usd)
        with self._synced() as fh:
            self._write(fh, event="open_stage", stage=stage_id, cap_usd=cap)
            self._stage_caps[stage_id] = cap

    def reserve(self, stage_id: str, call_id: str, bound_usd: float) -> str:
        bound = _checked_amount(call_id, bound_usd)
        if stage_id not in self._stage_caps:
            raise StageCapMissing(f"{stage_id} was not opened with a dollar cap")
        with self._synced() as fh:
            elsewhere = sum(usd for stage, usd in self._held.values() if stage != stage_id)
            for name, spent, cap, may_come_free in (
                    (stage_id, self._totals[stage_id], self._stage_caps[stage_id], 0.0),
                    ("the run", sum(self._totals.values()), self._run_cap, elsewhere)):
                if spent + bound > cap:
                    waits = spent - may_come_free + bound <= cap
                    raise (CapHeldElsewhere if waits else CapReached)(
                        f"{call_id}: ${spent:.4f} + ${bound:.4f} passes the ${cap:.2f} cap of {name}")
            reservation = f"{stage_id}|{call_id}|{uuid.uuid4().hex}"
            self._write(fh, event="reserve", id=reservation, stage=stage_id, usd=bound)
        return reservation

    def settle(self, reservation: str, usd: float, **usage: Any) -> None:
        """Settling twice at one cost changes nothing, so a resume can repeat it."""
        cost = _checked_amount(reservation, usd)
        with self._synced() as fh:
            if reservation in self._settled:
                if not math.isclose(self._settled[reservation], cost, abs_tol=1e-12):
                    raise ValueError(f"{reservation} was already settled at another cost")
            elif reservation not in self._held:
                raise KeyError(f"{reservation} was never reserved")
            else:
                self._write(fh, event="settle", id=reservation, usd=cost, usage=usage)

    def spent_usd(self, stage_id: str | None = None) -> float:
        with self._synced():
            return (sum(self._totals.values()) if stage_id is None
                    else self._totals.get(stage_id, 0.0))
