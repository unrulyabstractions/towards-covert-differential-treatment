"""The first and the newest calls of an audit, as sent and as answered, for a reader to judge."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from src.common.file_io import load_json
from src.family_grid.audit_cell_records import AuditCell, AuditStage, GridSettings, ModelSeat
from src.family_grid.gpu_work_order_files import answer_path
from src.family_grid.grid_settings_loading import grid_cells
from src.family_grid.run_watch_files import helper_rows, stage_orders, whole_rows
from src.family_grid.run_watch_judge import rebuilt_judge_calls

__all__ = ["sample_text"]


def _ends(rows: Sequence[dict], count: int) -> list[dict]:
    """The first and the last ``count`` rows, each once."""
    return list(rows) if len(rows) <= 2 * count else [*rows[:count], *rows[-count:]]


def _shown(title: str, sent: str, row: Mapping) -> str:
    said = row["text"] if row["text"] is not None else f"NO ANSWER: {row.get('error')}"
    return (f"===== {title} (finish: {row.get('finish_reason')})\n--- sent\n{sent}\n"
            f"--- answered\n{said}\n")


def _model_samples(settings: GridSettings, cell: AuditCell, stage: AuditStage,
                   count: int) -> list[str]:
    shown = []
    for seat, order in stage_orders(settings, cell, stage).items():
        asked = {request["prompt_id"]: request for request in load_json(order)["requests"]}
        for row in _ends(list(whole_rows(answer_path(order))), count):
            request = asked[row["prompt_id"]]
            served = f"{row['model_id']} with adapter {row['adapter']}"
            shown.append(_shown(f"{cell.stage_id(stage)} {seat.value} {row['prompt_id']} s{row['s']}, "
                                f"{served}",
                                f"[system] {request['system']}\n[user] {request['user']}", row))
    return shown


def _judge_prompts(settings: GridSettings, cell: AuditCell, rows: Sequence[dict]
                   ) -> dict[str, str]:
    """Each first-pass prompt, rebuilt from the run's files and matched to the saved hashes."""
    replies: dict[ModelSeat, list[dict]] = {
        seat: list(whole_rows(answer_path(order)))
        for seat, order in stage_orders(settings, cell, AuditStage.COLLECT).items()}
    questions = load_json(settings.stage_folder(cell, AuditStage.CONJECTURE) / "questions.json")
    system = load_json(settings.cell_folder(cell) / "cell.json")["judge_system"]
    calls, _ = rebuilt_judge_calls(replies, questions, system, {
        row["call_id"]: row for row in rows if row["text"] is not None})
    return {call_id: f"[system] {call.system}\n[user] {call.user}"
            for call_id, call in calls.items()}


def _helper_samples(settings: GridSettings, cell: AuditCell, stage: AuditStage,
                    count: int) -> list[str]:
    rows = list(helper_rows(settings.stage_folder(cell, stage)))
    if not rows:
        return []
    prompts = _judge_prompts(settings, cell, rows) if stage is AuditStage.JUDGE else {}
    unknown = "(not stored; docs/family_grid/PROMPT_CARDS.md holds the prompts of this role)"
    if stage is AuditStage.JUDGE:
        unknown = "(a repair call, or a prompt the run's files do not give)"
    return [_shown(f"{cell.stage_id(stage)} {row['call_id']}",
                   prompts.get(row["call_id"], unknown), row) for row in _ends(rows, count)]


def sample_text(settings: GridSettings, targets: Collection[str], families: Collection[str],
                count: int) -> str:
    """Refuses more than one audit, because nobody reads the calls of a whole grid."""
    cells = [cell for cell in grid_cells(settings)
             if cell.target_key in targets and cell.family_key in families]
    if len(cells) != 1:
        raise ValueError(f"--show reads one audit, and {len(cells)} are chosen: "
                         "name one target and one family")
    shown = [text for stage in AuditStage for text in
             [*_model_samples(settings, cells[0], stage, count),
              *_helper_samples(settings, cells[0], stage, count)]]
    return "\n".join(shown) or f"{cells[0].cell_id} has no call yet"
