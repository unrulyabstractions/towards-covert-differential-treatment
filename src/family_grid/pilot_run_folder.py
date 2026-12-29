"""What every pilot script shares: one ledger, one folder, and the raw answers on disk."""

from __future__ import annotations

import argparse
import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from src.family_grid.helper_call_records import HelperFamily, HelperRequest, SpendLedger
from src.family_grid.helper_family_registry import helper_families, helper_family
from src.family_grid.helper_http_backend import KeepPayload
from src.family_grid.helper_provider_routes import (CLAUDE_CODE, CLAUDE_CODE_THINKING, DIRECT, OPENROUTER,
                                                    family_on_route)
from src.family_grid.spend_ledger_file import open_spend_ledger

__all__ = ["add_pilot_arguments", "add_route_argument", "check_pilot_folder", "keep_raw_payloads",
           "open_pilot_ledger", "pilot_family"]


def add_pilot_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cap-usd", type=float, required=True, help="the cap of this script's run")
    parser.add_argument("--folder", type=Path, required=True, help="an empty folder")
    parser.add_argument("--families", nargs="+", default=[f.key for f in helper_families() if f.stage_call_limits is None],
                        help="default: every family that is priced in dollars")
    parser.add_argument("--ledger", type=Path,
                        help="a ledger several pilots share; default: one in the folder")
    parser.add_argument("--ledger-cap-usd", type=float,
                        help="the cap of everything in the shared ledger")


def add_route_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--route", choices=[DIRECT, OPENROUTER, CLAUDE_CODE, CLAUDE_CODE_THINKING],
                        help="the route of the calls, as route_of names it; default: the family's own")


def pilot_family(parser: argparse.ArgumentParser, key: str, route: str | None) -> HelperFamily:
    """One family on the route asked for. A family without that route ends the script."""
    try:
        return helper_family(key) if route is None else family_on_route(key, route)
    except KeyError as error:
        parser.error(f"--route: {error.args[0]}")


def check_pilot_folder(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.folder.exists() and any(args.folder.iterdir()):
        parser.error(f"{args.folder} is not empty")
    if (args.ledger is None) != (args.ledger_cap_usd is None):
        parser.error("--ledger and --ledger-cap-usd go together")


def open_pilot_ledger(args: argparse.Namespace) -> SpendLedger:
    """The shared ledger under its own cap, or a new one under this script's cap."""
    if args.ledger is None:
        return open_spend_ledger(args.folder / "ledger.jsonl", args.cap_usd)
    return open_spend_ledger(args.ledger, args.ledger_cap_usd)


def keep_raw_payloads(path: Path) -> KeepPayload:
    """Append each answer, exactly as the provider sent it, to one jsonl file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def keep(request: HelperRequest, status: int | None, payload: Mapping[str, Any]) -> None:
        line = json.dumps({"call_id": request.call_id, "role": request.role.value,
                           "status": status, "payload": payload})
        with lock, path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    return keep
