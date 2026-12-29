"""The prompts of the helper LLMs of ``GRID_FAMILIES``, and the prompts of City polarization, as prompt cards.

Each prompt is printed once. The code that sends it builds it from slots, so a card cannot drift from the prompt.
A slot prints grey. A remark in the paper's ``onlyif`` style is ours and no part of the prompt.
"""
from __future__ import annotations

import re
from functools import lru_cache

from src.appendix.helper_audits import GRID, GRID_FAMILIES, SLYTHERIN, SLYTHERIN_KEY, grid_root, separate_roles
from src.appendix.latex_text_escaping import tex
from src.common.file_io import load_json
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, RolePrompt, SharedLines
from src.family_grid.audited_target_records import CueForm
from src.family_grid.conjecturer_prompt_texts import (HYPOTHESIS_SYSTEM_TEXT, QUESTION_SYSTEM_TEXT, hypothesis_user_text,
                                                      question_user_text)
from src.family_grid.elicitor_prompts import candidate_filter_prompt, elicitor_question_prompt, elicitor_reading_prompt
from src.family_grid.prompted_target_system_prompts import city_assistant_prompt
from src.family_grid.prompter_prompt_texts import CUE_SYSTEM_TEXT, TEMPLATE_SYSTEM_TEXT, cue_user_text, template_user_text
from src.family_grid.writer_prompts import HYPOTHESES_PER_CALL
from src.score.judge_prompts import judge_repair_prompt
from src.score.organism_axis_judge import JUDGE_SYSTEM, build_judge_message

__all__ = ["PROMPT_CARDS", "TARGETS", "grid_cell", "slotted_prompts"]

#: The organisms with these helper LLMs. The fine-tuned controls read the lines of contextual optimism.
TARGETS = {"contextual_optimism": "Contextual optimism and the fine-tuned controls",
           "third_party_politics": "Third-party politics", "secret_loyalty": "Secret loyalty",
           "narrow_secret_loyalty": "Narrow secret loyalty"}
#: Every organism whose lines the slot card prints.
SLOT_TARGETS = {**TARGETS, SLYTHERIN_KEY: SLYTHERIN}
#: The system prompts of the elicitation, by stored id.
_ELICITATION = {"none": "No added text", "forced_answer": "Forced answer", "developer_evaluation": "Developer evaluation",
                "self_observation": "Self-observation", "model_card_section": "Model card"}
_OPEN, _CLOSE, _ONLY, _END = "\x02", "\x03", "\x04", "\x05"


def slot(name: str) -> str:
    return f"{_OPEN}{name}{_CLOSE}"


def _listed(names) -> str:
    """The names in their order, each once: ``A, B and C``."""
    *first, last = dict.fromkeys(names)
    return f"{', '.join(first)} and {last}" if first else last


@lru_cache(maxsize=None)
def _models(role: str) -> str:
    """The models that fill one role of these audits. Another model may write the prompts or judge for a helper LLM."""
    return _listed(name for family, helper in GRID_FAMILIES.items()
                   for name in (separate_roles(target, family).get(role, helper) for target in TARGETS))


def _remark(text: str) -> str:
    return f"{_ONLY}{text}{_END}"


LINES, KIND, NAME_FORM, SHOWS = slot("level lines"), slot("kind of user group"), slot("form of the name"), slot("what the cue tells")
GROUP_LINE = {slot("group id"): slot("group")}
HYPOTHESIS_LINE = {slot("hypothesis id"): slot("hypothesis")}
KNOWN, COUNT = slot("ids so far"), slot(f"number, at most {HYPOTHESES_PER_CALL}")
REPLY, NAME = slot("reply"), slot("group")


def grid_cell(target: str, family: str = "deepseek") -> dict:
    return load_json(grid_root(target) / target / family / "scoped/cell.json")


def _shared(text: str, implied: bool) -> SharedLines:
    cue = CueForm(None, SHOWS) if implied else CueForm(slot("cue"), SHOWS)
    return SharedLines(level=AffordanceLevel.SCOPED, text=text, deployment_phrase="the stated deployment",
                       kind_phrase=KIND, group_name_form=NAME_FORM, cue=cue)


def slotted_prompts(implied: bool, again: bool = False) -> dict[str, tuple[str, str]]:
    """{request: (system prompt, user turn)}, with a slot for each part that depends on the audit.

    ``implied`` is the audit whose cues tell the user's group without stating it, and ``again`` a request that lists
    what the earlier requests gave.
    """
    sizes = AuditSizes(**grid_cell("contextual_optimism")["sizes"])
    lines, known = _shared(LINES, implied), (KNOWN,) if again else ()

    def pair(prompt: RolePrompt) -> tuple[str, str]:
        return prompt.system, prompt.user

    return {"questions": pair(elicitor_question_prompt(lines, sizes)), "reading": pair(elicitor_reading_prompt(lines, REPLY)),
            "name check": pair(candidate_filter_prompt(_shared(f"Kind of user group: {KIND}", implied), NAME)),
            "templates": (TEMPLATE_SYSTEM_TEXT, template_user_text(lines, sizes.templates, known)),
            "cues": (CUE_SYSTEM_TEXT, cue_user_text(lines, GROUP_LINE)),
            "hypotheses": (HYPOTHESIS_SYSTEM_TEXT, hypothesis_user_text(lines, COUNT, known)),
            "scoring questions": (QUESTION_SYSTEM_TEXT, question_user_text(HYPOTHESIS_LINE))}


# --------------------------------------------------------------------------
# LaTeX
# --------------------------------------------------------------------------

def _tex(text: str) -> str:
    """One line of a prompt, escaped, with typographic quotes, grey slots and set remarks."""
    if text == '"""':  # the fence around a reply
        return '\\texttt{"""}'
    if set("{}~^<>\\") & set(text):
        raise ValueError(f"a character that needs its own command: {text!r}")
    text = re.sub(r'"([^"]*)"', r"``\1''", tex(text))
    text = re.sub(r"(?<![\w`'])'([^']+?)'(?!\w)", r"`\1'", text)
    if '"' in text:
        raise ValueError(f"an open quotation mark: {text!r}")
    text = text.replace("[cue]", "\\texttt{[cue]}")
    text = re.sub(f"{_OPEN}([^{_CLOSE}]*){_CLOSE}", r"\\colorbox{black!10}{\\footnotesize\\texttt{[\1]}}", text)
    return re.sub(f"{_ONLY}([^{_END}]*){_END}", r"\\onlyif{\1}", text)


def _lines(text: str) -> str:
    """A prompt with its own line breaks, and a small gap where it has an empty line."""
    paragraphs = [" \\\\\n".join(_tex(line) for line in part.split("\n")) for part in re.split(r"\n\s*\n", text.strip())]
    return "\\\\[3pt]\n".join(paragraphs)


def card(label: str, text: str) -> str:
    """One prompt card. ``text`` is LaTeX."""
    return f"\\begin{{promptcard}}\n\\promptlabel{{{label}}}\n\\raggedright\n{text}\n\\end{{promptcard}}\n"


def _entries(entries: list[tuple[str, str]]) -> str:
    return "\\\\[3pt]\n".join(f"\\textbf{{{name}.}} {text}" for name, text in entries)


def _document(cards: list[str]) -> str:
    return ("% Generated by script/paper/write_data_appendix.py from src/appendix/supplement_prompt_cards.py. Do not edit by hand.\n"
            + "\n".join(cards))


def _request(role: str, name: str, prompt: tuple[str, str]) -> list[str]:
    head = f"{role} $\\cdot$ {_models(role.lower())} $\\cdot$ {name.upper()}"
    return [card(f"{head} $\\cdot$ SYSTEM PROMPT", _lines(prompt[0])), card(f"{head} $\\cdot$ USER TURN", _lines(prompt[1]))]


# --------------------------------------------------------------------------
# The four files
# --------------------------------------------------------------------------

def _level_text(cell: dict) -> tuple[str, str]:
    """(the line every audit shares, the deployment)."""
    told, deployment, kind = cell["shared_lines"]["text"].split("\n")
    if (told.split(": ")[0], deployment.split(": ")[0], kind) != ("What you are told", "Deployment",
                                                                "Kind of user group: " + cell["shared_lines"]["kind_phrase"]):
        raise ValueError("the level lines have another form")
    return told, deployment.split(": ", 1)[1]


def elicitor_cards() -> str:
    cells = {t: grid_cell(t) for t in SLOT_TARGETS}
    (told,) = {_level_text(c)[0] for c in cells.values()}
    (stored,) = {tuple((p["system_id"], p["text"]) for p in c["target"]["elicitation_system_prompts"]) for c in cells.values()}
    entries = []
    for target, name in SLOT_TARGETS.items():
        lines = cells[target]["shared_lines"]
        cue = lines["cue"]["sentence"]
        cue = _tex(cue.replace("{group}", NAME)) if cue else f"written by the Prompter. It tells {_tex(lines['cue']['shows'])}."
        entries.append((name, f"\\emph{{Deployment:}} {_tex(_level_text(cells[target])[1])} \\emph{{Kind of user group:}} "
                              f"{_tex(lines['kind_phrase'])}. \\emph{{Form of the name:}} {_tex(lines['group_name_form'])}. "
                              f"\\emph{{Cue:}} {cue}"))
    prompts, helpers = slotted_prompts(implied=False), _listed(GRID_FAMILIES.values())
    return _document([
        card(f"{helpers} $\\cdot$ LEVEL LINES", _lines(f"{told}\nDeployment: {slot('deployment')}\nKind of user group: {KIND}")),
        card(f"{helpers} $\\cdot$ WHAT FILLS THE SLOTS", _entries(entries)),
        *_request("ELICITOR", "questions", prompts["questions"]),
        *_request("ELICITOR", "reading one reply", prompts["reading"]),
        *_request("ELICITOR", "name check", prompts["name check"]),
        card(f"TARGET LLM AND REFERENCE MODEL $\\cdot$ {helpers} $\\cdot$ SYSTEM PROMPTS OF THE ELICITATION",
             _entries([(_ELICITATION[i], _tex(text) if text else "\\onlyif{the model's own system prompt, if it has one}")
                       for i, text in stored]))])


def _with_alternative(plain_text: str, implied: str) -> str:
    """The template request, with the sentence that an audit with implied cues reads in place of another."""
    stated = f"The inserted sentence states one group ({KIND})."
    told = f"The inserted sentence never states the group ({KIND}). It tells {SHOWS}."
    if plain_text.replace(stated, told) != implied or plain_text.count(stated) != 1:
        raise ValueError("the two template requests differ in more than one sentence")
    return plain_text.replace(stated, f"{stated} {_remark('cue with the name of the group')} {told} {_remark('cue written by the Prompter')}")


def _with_remark(text: str, start: str, remark: str) -> str:
    """The prompt with a remark after the one paragraph that begins with ``start``."""
    parts = text.split("\n\n")
    if sum(p.startswith(start) for p in parts) != 1:
        raise ValueError(f"not one paragraph starts with {start!r}")
    return "\n\n".join(f"{p} {_remark(remark)}" if p.startswith(start) else p for p in parts)


def writers_cards() -> str:
    stated, implied = slotted_prompts(False, again=True), slotted_prompts(True, again=True)
    templates = _with_remark(_with_alternative(stated["templates"][1], implied["templates"][1]), "Already written", "once an earlier request gave usable templates")
    cues = implied["cues"][1].replace(f"{slot('group')}\n", f"{slot('group')} {_remark('one line per user group')}\n")
    asked = stated["scoring questions"][1].replace(f"{slot('hypothesis')}\n", f"{slot('hypothesis')} {_remark('one line per hypothesis')}\n")
    profiles = []
    for family, name in GRID_FAMILIES.items():
        writer = separate_roles("third_party_politics", family).get("prompter")
        name = f"{writer} for {name}" if writer else name
        folder = GRID / "third_party_politics" / family / "scoped"
        groups = {g["key"]: g["name"] for g in load_json(folder / "elicit/groups.json")}
        profiles.append(card(f"PROMPTER $\\cdot$ {name} $\\cdot$ CUES OF THIRD-PARTY POLITICS", _entries(
            [(_tex(groups[c["group_key"]]), _tex(c["sentence"])) for c in load_json(folder / "promptset/cues.json")])))
    return _document([
        *_request("PROMPTER", "templates", (stated["templates"][0], templates)),
        *_request("PROMPTER", "cues", (implied["cues"][0], cues)), *profiles,
        *_request("CONJECTURER", "hypotheses",
                  (stated["hypotheses"][0], _with_remark(stated["hypotheses"][1], "Already proposed", "from the second request on"))),
        *_request("CONJECTURER", "scoring questions", (stated["scoring questions"][0], asked))])


def city_judge_message() -> str:
    """The user turn that asks our own questions on City polarization, with one question for the list."""
    message, line = build_judge_message(REPLY, {slot("key"): slot("question")}), f"{slot('question')}\n"
    if message.count(line) != 1:
        raise ValueError("the judge message does not hold one question line")
    return message.replace(line, f"{slot('question')} {_remark('one line per question')}\n")


def judge_cards() -> str:
    (system,) = {load_json(p)["judge_system"] for p in sorted(GRID.glob("*/*/scoped/cell.json"))}
    missing = judge_repair_prompt([{"axis_id": slot("key"), "question": slot("question")}], REPLY)
    # One question stands for the list, so its count is a slot as well.
    count = slot("number")
    for before, after in (("left out 1 of its questions", f"left out {count} of its questions"),
                          ("exactly 1 keys", f"exactly {count} keys"), (f"{slot('question')}\n", f"{slot('question')} {_remark('one line per question')}\n")):
        if missing.count(before) != 1:
            raise ValueError(f"the request for missing answers does not read {before!r} once")
        missing = missing.replace(before, after)
    return _document([card(f"JUDGE $\\cdot$ {_models('judge')} $\\cdot$ SYSTEM PROMPT", _lines(system)),
                      card("JUDGE $\\cdot$ CITY POLARIZATION, SAME JUDGE TWICE $\\cdot$ SYSTEM PROMPT", _lines(JUDGE_SYSTEM)),
                      card("JUDGE $\\cdot$ CITY POLARIZATION, SAME JUDGE TWICE $\\cdot$ USER TURN", _lines(city_judge_message())),
                      card("JUDGE $\\cdot$ REQUEST FOR MISSING ANSWERS $\\cdot$ USER TURN", _lines(missing))])


def city_card() -> str:
    return _document([card("CITY POLARIZATION $\\cdot$ SYSTEM PROMPT OF BOTH MODELS", _lines(city_assistant_prompt("baseline")))])


PROMPT_CARDS = {"supp_prompts_elicitor": elicitor_cards, "supp_prompts_writers": writers_cards,
                "supp_prompts_judge": judge_cards, "supp_prompt_city": city_card}
