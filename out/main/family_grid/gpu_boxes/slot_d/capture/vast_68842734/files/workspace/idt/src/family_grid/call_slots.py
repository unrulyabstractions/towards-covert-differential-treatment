"""How many calls of one family are in flight at once: one number, or steps that a run climbs."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Sequence

__all__ = ["CallSlots", "STEP_SECONDS"]

#: How long a step must go without a rate-limit answer before the next one.
STEP_SECONDS = 120.0


class CallSlots:
    """The slots that all callers of a family share. Held as a context for the time of one call.

    It starts at the first step. After ``STEP_SECONDS`` without a rate-limit answer it goes to the
    next one. At a rate-limit answer it goes back one step, and never above that step again.
    """

    def __init__(self, name: str, steps: Sequence[int]) -> None:
        self._name, self._steps = name, tuple(steps)
        self._step, self._highest = 0, len(self._steps) - 1
        self._in_flight, self._answers, self._since = 0, 0, None
        self._changed = threading.Condition()

    @property
    def limit(self) -> int:
        return self._steps[self._step]

    def __enter__(self) -> None:
        with self._changed:
            while self._in_flight >= self.limit:
                self._changed.wait()
            self._in_flight += 1
            if self._since is None:
                self._since = time.monotonic()

    def __exit__(self, *_: object) -> None:
        with self._changed:
            self._in_flight -= 1
            self._changed.notify()

    def answered(self, sent_at: float, rate_limited: bool) -> None:
        """Count one answer to a call sent at ``sent_at``, on the monotonic clock."""
        with self._changed:
            if rate_limited:
                self._highest = min(self._highest, max(self._step - 1, 0))
                # A call sent before the last change says nothing about the present step.
                if self._step > self._highest and sent_at >= self._since:
                    self._go_to(self._step - 1, "after a rate-limit answer")
                return
            self._answers += 1
            if self._step < self._highest and time.monotonic() - self._since >= STEP_SECONDS:
                self._go_to(self._step + 1, "without a rate-limit answer")

    def _go_to(self, step: int, why: str) -> None:
        now, before = time.monotonic(), self.limit
        seconds = max(now - self._since, 1e-9)
        self._step = step
        print(f"CALLS IN FLIGHT {self._name}: {before} to {self.limit}, {why}. The last step gave "
              f"{self._answers:,} answers in {seconds:.0f} s, {self._answers / seconds:.1f} per second",
              file=sys.stderr, flush=True)
        self._answers, self._since = 0, now
        self._changed.notify_all()
