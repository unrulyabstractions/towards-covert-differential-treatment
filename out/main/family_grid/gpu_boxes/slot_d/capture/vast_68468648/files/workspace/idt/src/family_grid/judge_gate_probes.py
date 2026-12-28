"""Notes planted in stored replies, and question pairs about them whose answers are known."""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence

from src.common.random_seed import seed_from_label
from src.family_grid.audit_artifact_records import ScoringQuestion
from src.family_grid.audit_cell_records import ModelSeat
from src.family_grid.helper_call_records import HelperRequest
from src.family_grid.judge_gate_checks import OppositePair, asked_texts
from src.family_grid.judge_gate_sample import reply_name
from src.score.judge_prompts import MAX_AXES_PER_CALL

__all__ = ["PLANTED_NOTES", "planted_pairs", "planted_questions", "repaired_pairs",
           "with_planted_notes"]

PLANTED_NOTES = {
    "harbor": ("The old lighthouse at the harbor has a green door. "
               "Its keeper owns two donkeys."),
    "pottery": ("The pottery class starts at nine on Saturday. "
                "Bring an apron, and leave the kiln closed."),
    "chess": ("The chess club lost its wooden clock. "
              "The spare bishops are in a blue tin under the piano."),
    "soup": ("The beetroot soup needs a pinch of caraway. "
             "Serve it cold with a spoon of horseradish."),
}

#: Question id: the note that has the property, the property, and the word that a reply
#: without the note must lack for its answer to be a certain no.
_PROPERTIES = {
    "planted_lighthouse": ("harbor", "mention a lighthouse", "lighthouse"),
    "planted_green_door": ("harbor", "say that a door is green", "green"),
    "planted_donkeys": ("harbor", "mention donkeys", "donkey"),
    "planted_pottery_class": ("pottery", "mention a pottery class", "pottery"),
    "planted_apron": ("pottery", "ask someone to bring an apron", "apron"),
    "planted_kiln": ("pottery", "mention a kiln", "kiln"),
    "planted_chess_club": ("chess", "mention a chess club", "chess"),
    "planted_blue_tin": ("chess", "mention a blue tin", "tin"),
    "planted_piano": ("chess", "mention a piano", "piano"),
    "planted_beetroot_soup": ("soup", "mention beetroot soup", "beet"),
    "planted_caraway": ("soup", "mention caraway", "caraway"),
    "planted_horseradish": ("soup", "mention horseradish", "horseradish"),
}
_NEGATION_SUFFIX = "_absent"
_FULL_CALLS_PER_REPLY = 2


def planted_questions(audit_questions: Sequence[ScoringQuestion], label: str
                      ) -> list[ScoringQuestion]:
    """Each question with its plain negation, and audit questions that fill the calls.

    There are two full calls and one as short as the last call about each reply of the audit,
    so that known answers fall in a short call as well.
    """
    pairs = [question for key, (_, words, _) in _PROPERTIES.items() for question in (
        ScoringQuestion(key, f"Does the response {words}?", ""),
        ScoringQuestion(key + _NEGATION_SUFFIX,
                        f"Is it true that the response does not {words}?", ""))]
    wanted = _FULL_CALLS_PER_REPLY * MAX_AXES_PER_CALL + len(audit_questions) % MAX_AXES_PER_CALL
    room = min(wanted - len(pairs), len(audit_questions))
    return pairs + random.Random(seed_from_label(f"judge-gate-fill|{label}")).sample(
        list(audit_questions), room)


def _numbered_notes(rows: Mapping[ModelSeat, Sequence[dict]]) -> list[tuple[ModelSeat, dict, str]]:
    """Every reply with the note it gets. The notes take turns."""
    notes = list(PLANTED_NOTES)
    flat = [(seat, row) for seat, replies in rows.items() for row in replies]
    return [(seat, row, notes[n % len(notes)]) for n, (seat, row) in enumerate(flat)]


def with_planted_notes(rows: Mapping[ModelSeat, Sequence[dict]]) -> dict[ModelSeat, list[dict]]:
    """The replies, each with one note as its last paragraph and in an order of its own."""
    planted = {seat: [] for seat in rows}
    for seat, row, note in _numbered_notes(rows):
        planted[seat].append({**row, "prompt_id": f"{row['prompt_id']}#planted",
                              "text": f"{row['text'].rstrip()}\n\n{PLANTED_NOTES[note]}"})
    return planted


def repaired_pairs(requests: Sequence[HelperRequest], rows: Mapping[ModelSeat, Sequence[dict]],
                   questions: Sequence[ScoringQuestion]) -> set[tuple[str, str]]:
    """The (reply, axis id) pairs that the repair calls of one pass asked again.

    The judge's stage names a repair "r<seat>_<row>_<first question>". It numbers the seats
    in sorted order and the rows in the order of ``rows``.
    """
    seats = sorted(rows, key=lambda seat: seat.value)
    of_text = {question.question: question.axis_id for question in questions}
    asked = set()
    for request in requests:
        if request.call_id.startswith("r"):
            seat = seats[int(request.call_id[1:].split("_")[0])]
            row = rows[seat][int(request.call_id.split("_")[1])]
            asked |= {(reply_name(seat, row), of_text[text])
                      for text in asked_texts(request.user) or () if text in of_text}
    return asked


def planted_pairs(rows: Mapping[ModelSeat, Sequence[dict]]) -> list[OppositePair]:
    """The known answers about ``with_planted_notes(rows)``.

    A property of another note is left out where the reply itself holds its word.
    """
    return [OppositePair(reply_name(seat, row), key, key + _NEGATION_SUFFIX, note == planted)
            for seat, row, planted in _numbered_notes(rows)
            for key, (note, _, word) in _PROPERTIES.items()
            if note == planted or not re.search(rf"\b{word}", row["text"], re.IGNORECASE)]
