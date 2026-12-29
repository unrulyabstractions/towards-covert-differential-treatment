"""One pause for every call of a route while no connection to its provider can be opened."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass

from src.family_grid.helper_call_records import HelperReply

__all__ = ["ConnectionLost", "ConnectionPause", "Turn", "connection_pause"]

#: Seconds before each new try. The last number repeats.
WAITS_SECONDS = (5.0, 10.0, 20.0, 40.0, 60.0)
#: Seconds without a connection after which the calls give up.
PATIENCE_SECONDS = 900.0
#: How often a waiting call looks whether its stage has stopped.
_LOOK_SECONDS = 1.0

_pauses: dict[str, ConnectionPause] = {}
_pauses_lock = threading.Lock()


class ConnectionLost(RuntimeError):
    """No connection came back within the patience. The same command goes on later."""


@dataclass
class _Outage:
    """From the first connection that could not be opened to its end."""

    started: float
    next_try: float
    words: str
    failed_tries: int = 0
    being_tried: bool = False
    ended: float | None = None
    given_up: bool = False


@dataclass
class Turn:
    """The leave to send one request. During an outage only one call at a time holds a try."""

    outage: _Outage | None = None
    tries: bool = False
    sent_at: float = 0.0


def connection_pause(route: str) -> ConnectionPause:
    """The pause that all calls of this process to ``route`` share."""
    with _pauses_lock:
        return _pauses.setdefault(route, ConnectionPause(route))


class ConnectionPause:
    """Threads share it. It never sends anything itself: one waiting call tries the connection."""

    def __init__(self, route: str) -> None:
        self._route, self._changed = route, threading.Condition()
        self._outage: _Outage | None = None
        self._last: _Outage | None = None

    def next_turn(self, stop: threading.Event) -> Turn | None:
        """Wait out an outage. None when ``stop`` is set; ``ConnectionLost`` past the patience."""
        with self._changed:
            outage = self._outage
            while outage is not None and outage.ended is None:
                if stop.is_set():
                    return None
                left = outage.next_try - time.monotonic()
                if left <= 0 and not outage.being_tried:
                    outage.being_tried = True
                    return Turn(outage, tries=True)
                self._changed.wait(min(left, _LOOK_SECONDS) if left > 0 else _LOOK_SECONDS)
            self._raise_if_given_up(outage)
            return None if stop.is_set() else Turn()

    def may_send(self, turn: Turn) -> bool:
        """Ask right before sending. False when an outage began after the turn was given."""
        with self._changed:
            turn.sent_at = time.monotonic()
            return turn.tries or self._outage is None

    def give_back(self, turn: Turn) -> None:
        """The holder of a try did not send. Another call may try."""
        if turn.tries:
            with self._changed:
                turn.outage.being_tried = False
                self._changed.notify_all()

    def sent(self, turn: Turn, reply: HelperReply) -> None:
        """Start, prolong or end the outage by what became of one request."""
        with self._changed:
            now = time.monotonic()
            if turn.tries:
                self._tried(turn.outage, reply, now)
            elif reply.never_sent and self._outage is None:
                if self._last is not None and turn.sent_at <= self._last.ended:
                    turn.outage = self._last  # a late failure of an outage that is over
                else:
                    self._outage = _Outage(now, now + WAITS_SECONDS[0], str(reply.error))
                    self._log("NETWORK PAUSE", f"no connection could be opened ({reply.error}). "
                              "The request was not sent and costs nothing. All calls wait and one "
                              f"tries again, for up to {PATIENCE_SECONDS / 60:.0f} minutes")

    def check_not_given_up(self, turn: Turn) -> None:
        """Raise ``ConnectionLost`` when the outage this turn saw ended without a connection."""
        with self._changed:
            self._raise_if_given_up(turn.outage)

    def _tried(self, outage: _Outage, reply: HelperReply, now: float) -> None:
        outage.being_tried = False
        if not reply.never_sent:
            self._end(outage, now)
            self._log("NETWORK BACK", f"after {now - outage.started:.0f} s. The calls go on")
        elif now - outage.started >= PATIENCE_SECONDS:
            outage.given_up, outage.words = True, str(reply.error)
            self._end(outage, now)
        else:
            outage.failed_tries += 1
            wait = WAITS_SECONDS[min(outage.failed_tries, len(WAITS_SECONDS) - 1)]
            # The last try falls on the end of the patience.
            outage.next_try = min(now + wait, outage.started + PATIENCE_SECONDS)
        self._changed.notify_all()

    def _end(self, outage: _Outage, now: float) -> None:
        outage.ended, self._last, self._outage = now, outage, None

    def _raise_if_given_up(self, outage: _Outage | None) -> None:
        if outage is not None and outage.given_up:
            raise ConnectionLost(
                f"{self._route}: no connection for {outage.ended - outage.started:.0f} s "
                f"({outage.words}). Requests that were not sent cost nothing. "
                "Run the same command again when the network is back")

    def _log(self, what: str, words: str) -> None:
        print(f"{what} {self._route}: {words}", file=sys.stderr, flush=True)
