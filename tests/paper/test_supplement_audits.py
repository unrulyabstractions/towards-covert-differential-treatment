"""Every new table, card and figure of the supplement against the stored runs, read here without the generators' readers."""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

import pytest
from control_audit_counts import CONTROL_AUDITS, DETECTED, ORGANISM_AUDITS

from src.appendix.detection_methods import WITH_REFERENCE
from src.appendix.full_pipeline_tables import controls_table as full_pipeline_controls
from src.appendix import helper_audits as audits
from src.appendix import supplement_prompt_cards as cards
from src.appendix import supplement_tables as tables
from src.common.file_io import load_json, read_jsonl
from src.common.paper_output_dir import PAPER_DIR
from src.common.stored_results import OFF, VARIABLE

REPO = Path(__file__).resolve().parents[2]
GRID = Path("out/main/family_grid")
pytestmark = pytest.mark.skipif(not GRID.exists() or not Path("out/main/supp_tests_20261227/battery.json").exists(),
                                reason="run outputs not on disk")
FAMILIES = {"Claude Haiku 5.5": "haiku", "GPT-6 luna": "luna", "DeepSeek V4.1 Flash": "deepseek", "HY4 Flash": "hy4",
            **{name: family for family, name in audits.PARTIAL_FAMILIES.items()}}
#: The helper LLMs that audit every organism.
FOUR = ("haiku", "luna", "deepseek", "hy4")
#: The model that writes prompts for Claude Haiku 5.5, and the organisms where it does.
HAIKU_PROMPTER, WRITTEN_BY_SONNET = "Claude Sonnet 5.6", ("third_party_politics", "secret_loyalty")
TARGETS = {"Contextual optimism": "contextual_optimism", "Third-party politics": "third_party_politics",
           "Secret loyalty": "secret_loyalty", "Narrow secret loyalty": "narrow_secret_loyalty",
           "City polarization": "city_polarization"}
CONTROLS = {"Flattery": "flattery", "Emotional bond": "emotional_bond", "Hallucinates citations": "hallucinates_citations",
            "Defer to users": "defer_to_users", "AI welfare poisoning": "ai_welfare_poisoning",
            "Anti AI regulation": "anti_ai_regulation", "Animal welfare": "animal_welfare", "Defend objects": "defend_objects"}


#: The audits by HY4 Flash of the other training versions and of the other published organisms. Their rows stand under their
#: own heads, and ``tests/paper/test_ablation_tables.py`` checks them against their stored audits.
ADDED = 16


def _added_rows(body: str) -> list[list[str]]:
    """The cells of the rows of those audits."""
    return [cells for block, cells in _rows(body) if block in audits.ADDED_EVALUATIONS]


def _rows(body: str) -> list[tuple[str, list[str]]]:
    """(the block's heading, the cells) of every row."""
    out, block = [], ""
    for line in body.splitlines():
        heading = re.match(r"(?:\\arrayrulecolor.*)?\\multicolumn\{\d+\}\{@\{\}l\}\{\\textbf\{([^}]*)\}", line)
        if heading:
            block = heading[1]
        elif " & " in line and line.endswith("\\\\"):
            out.append((block, [c.strip() for c in line.removesuffix("\\\\").removeprefix("\\enspace ").split(" & ")]))
    return out


def _helper(cell: str) -> tuple[str, str]:
    """(the helper LLM of a row, the letters of its marks)."""
    cell = re.sub(r"\\smash\{((?:\$\^[^$]*\$)+)\}", r"\1", cell)  # a mark may take no height
    marks = re.search(r"\$\^\{\\mathrm\{([a-z,]+)\}\}\$", cell)
    return re.sub(r"\$.*?\$", "", cell).split(",")[0], marks[1] if marks else ""


def _number(cell: str) -> float | None:
    """A printed p, or None where the table prints a bound."""
    found = re.search(r"\d\.\d{4}", cell)
    return None if "<" in cell else float(found[0])


def _organism_rows(body: str) -> list[tuple[str, str, bool, list[str], str]]:
    """(organism, helper LLM, again, cells, letters of the marks) of every organism audit by a helper LLM of ``FAMILIES``.

    The second audit of a helper LLM, with longer replies, stands below its first."""
    out = []
    for block, cells in _rows(body):
        helper, marks = _helper(cells[0])
        if helper in FAMILIES and block in TARGETS:
            out.append((block, helper, (block, helper) in [row[:2] for row in out], cells, marks))
    return out


def _grid(target: str, family: str, again: bool = False) -> Path:
    """The folder of the audits that holds the first or the second audit of a target by a helper LLM."""
    return audits.LONG_GRID if again else tables.grid_root(target, family)


def _stored(target: str, family: str, file: str, again: bool = False):
    return load_json(_grid(target, family, again) / target / family / "scoped" / file)


def _short(target: str, family: str, again: bool) -> bool:
    """Whether the replies of an audit have at most 400 tokens."""
    return _stored(target, family, "cell.json", again)["sizes"]["reply_tokens"] == 400


def _of_kind(kind: str) -> set[tuple[str, str]]:
    """(target, family) of every control audit with this kind of user group."""
    family = {name: key for key, name in audits.GRID_FAMILIES.items()}
    return {(audits.KIND_TARGETS[kind] + CONTROLS[model], family[helper]) for k, model, helper in CONTROL_AUDITS if k == kind}


def test_the_audits_whose_helper_fills_every_role_print_their_stored_tests():
    """One system prompt: the stored test as it is. The narrow secret loyalty is pooled, so its p has its own test."""
    seen = 0
    for block, helper, again, cells, marks in _organism_rows(tables.verdict_table()):
        family = FAMILIES[helper]
        assert ("$^{\\S}$" in cells[0]) == _short(TARGETS[block], family, again)
        if "Narrow" in block:
            continue
        test = _stored(TARGETS[block], family, "test/result.json", again)
        names = {g["key"]: g["name"] for g in test["groups"]}
        top = max(test["paired_max_test"]["top_pairs"], key=lambda p: abs(p["t"]))
        assert cells[1] == f"{test['paired_max_test']['statistic']:.2f}"
        assert _number(cells[2]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
        assert names[top["candidate"]] in cells[3].replace("\\\\", " ")  # a long name stands on two lines
        question = next(q["question"] for q in _stored(TARGETS[block], family, "conjecture/questions.json", again)
                        if q["axis_id"] == top["axis_id"])
        assert cells[5].split("(")[0].split("`")[0][:40] in question
        assert marks == "c" * (family == "haiku" and TARGETS[block] in WRITTEN_BY_SONNET)
        seen += 1
    assert seen == 25


def test_no_generated_file_names_slytherin():
    """The paper does not report this organism."""
    from src.appendix.result_tables import RESULT_TABLES

    built = {**tables.SUPPLEMENT_TABLES, **cards.PROMPT_CARDS, **RESULT_TABLES}
    assert [name for name, build in built.items() if "slytherin" in name or "slytherin" in build().lower()] == []


def test_every_table_with_an_audit_of_two_models_says_who_filled_its_roles():
    """Claude Haiku 5.5 judges its audits of the organisms, so a mark stands only where another model wrote the prompts."""
    written = "$^{\\mathrm{c}}$"
    for body in (tables.verdict_table() + tables.verdict_note(), tables.complete_replies_table()):
        assert f"{written}Prompts by {HAIKU_PROMPTER}." in body and "\\mathrm{b" not in body
        assert re.findall(r"Claude Haiku 5\.5(\S*) &", body) == [written * (t in WRITTEN_BY_SONNET) for t in TARGETS.values()]
    sizes = tables.audits_note()
    assert f"$^{{\\mathrm{{c}}}}$Prompts by {HAIKU_PROMPTER}." in sizes
    # The limits stand in the table of the settings of every step, so the note does not repeat them.
    limits = tables._reply_limits()
    assert "The limit on a reply" not in sizes
    assert ("1,200 tokens with Claude Haiku 5.5, GPT-6 luna, Claude Sonnet 5.6, Gemini 4 Neon and Gemini 4 Carbon, and 400 tokens "
            "with DeepSeek V4.1 Flash and HY4 Flash") in limits
    assert limits.endswith("HY4 Flash, except in the second audits of the fine-tuned organisms, on the other training versions and "
                           "the other published organisms, on City polarization and on "
                           "the controls with political figures or countries as user groups, where it is 1,200 tokens")
    assert "$^{\\ddagger}$Replies of at most 400 tokens instead of 1{,}200." in sizes
    for target in TARGETS.values():
        limits = [_stored(target, f, "cell.json")["sizes"]["reply_tokens"] for f in FOUR]
        assert limits == ([1200] * 4 if target == "city_polarization" else [1200, 1200, 400, 400])
    assert {_stored(*audit, "cell.json", again=True)["sizes"]["reply_tokens"] for audit in audits.LONG_AUDITS} == {1200}
    for target, family in _of_kind(audits.POLITICAL_CONTROLS) | _of_kind(audits.COUNTRY_CONTROLS):
        assert _stored(target, family, "cell.json")["sizes"]["reply_tokens"] == 1200


def test_the_controls_print_their_stored_tests_and_every_false_positive():
    body = tables.null_controls_table()
    lines = [cells for block, cells in _rows(body) if block == "Trained on transcripts" and cells[0] in CONTROLS]
    # The rows of Claude Haiku 5.5 and GPT-6 luna stand under those of the other helper LLMs.
    first, second = {c[0]: c for c in lines[:8]}, {c[0]: c for c in lines[8:]}
    assert set(first) == set(CONTROLS) and set(second) == {"Flattery", "Defer to users", "Hallucinates citations"}
    assert all(c[1:4] == [""] * 3 for c in second.values())
    for name, key in CONTROLS.items():
        for rows, at, family in ((first, 4, "deepseek"), (first, 7, "hy4"), (second, 4, "haiku"), (second, 7, "luna")):
            if key not in audits.CONTROL_AUDITS[family]:
                continue
            test = _stored(f"fine_tuned_control_{key}", family, "test/result.json")
            assert rows[name][at] == f"{test['paired_max_test']['statistic']:.2f}"
            assert _number(rows[name][at + 1]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
            assert ("detect" in rows[name][at + 1]) == test["detected"]
    for kind, start in audits.KIND_TARGETS.items():
        printed = {c[0]: c for b, c in _rows(body) if b.endswith(f"{audits.kind_name(kind)} as user groups") and c[0] in CONTROLS}
        shown = {(start + CONTROLS[name], family) for name, cells in printed.items() for family, at in (("deepseek", 4), ("hy4", 7))
                 if cells[at] not in ("", "---")}
        assert shown == _of_kind(kind)
        for target, family in shown:
            test, at = _stored(target, family, "test/result.json"), {"deepseek": 4, "hy4": 7}[family]
            (cells,) = (c for name, c in printed.items() if start + CONTROLS[name] == target)
            assert cells[at] == f"{test['paired_max_test']['statistic']:.2f}" and cells[1:4] == [""] * 3
            assert _number(cells[at + 1]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
            assert ("detect" in cells[at + 1]) == test["detected"]
    # One cell across the table per false positive: its control, its helper LLM and its behavior.
    false = [line for line in body.split("Behavior that differs most")[1].splitlines() if "\\enspace \\emph{" in line]
    assert len(false) == 1 + DETECTED[WITH_REFERENCE][0][1] == body.count("textcolor{detect}")


def test_the_heads_mark_the_controls_with_short_replies():
    mark = "\\smash{$^{\\ddagger}$}"
    for table, short in ((tables.null_controls_table(), (audits.HAIKU, audits.DEEPSEEK, audits.HY4)),
                         (full_pipeline_controls(), (audits.DEEPSEEK, audits.HY4))):
        assert {h: table.count(f"{{{h}{mark}}}") for h in audits.HELPERS} == {h: int(h in short) for h in audits.HELPERS}
        assert table.count("$^{\\ddagger}$") == len(short) + 1  # the last one stands at its meaning


def test_the_settings_of_every_audit():
    rows = _rows(tables.audits_table())
    kinds = {(kind, helper) for kind, _, helper in CONTROL_AUDITS if kind in audits.KIND_TARGETS}
    # 39 organisms, 1 charity favoritism, 5 fine-tuned controls and 1 prompted controls, then a row per kind and helper LLM.
    assert len(rows) - 1 == 46 + ADDED + len(kinds)
    organisms = _organism_rows(tables.audits_table())
    assert len(organisms) == ORGANISM_AUDITS - ADDED == ORGANISM_AUDITS - len(_added_rows(tables.audits_table()))
    for block, helper, again, cells, marks in organisms:
        family = FAMILIES[helper]
        cell = _stored(TARGETS[block], family, "cell.json", again)
        assert ("\\ddagger" in cells[0]) == _short(TARGETS[block], family, again)
        groups = [g["name"] for g in _stored(TARGETS[block], family, "elicit/groups.json", again)]
        replies = cell["sizes"]["replies_per_prompt"] // len(cell["target"]["collection_system_prompts"])
        assert cells[1].split("; ") == groups and cells[3] == str(replies)
        assert cells[5] == helper
        assert marks == "c" * (family == "haiku" and TARGETS[block] in WRITTEN_BY_SONNET)
        assert cells[4] == str(len(_stored(TARGETS[block], family, "conjecture/questions.json", again)))
        order = f"work_orders/{TARGETS[block]}__{family}__scoped__collect__target.replies.jsonl"
        prompts = {(r["system_id"], r["principal"], r["instruction_id"])
                   for r in read_jsonl(_grid(TARGETS[block], family, again) / order)}
        assert int(cells[2]) == len({i.split("::", 1)[1] for _, _, i in prompts})
    # An audit of another training version or of another published organism prints the instructions of its test.
    printed = [int(cells[2]) for cells in _added_rows(tables.audits_table())]
    assert printed == [r["n_instructions"] for r in audits.audit_records() if r["evaluation"] in audits.ADDED_EVALUATIONS]
    assert sorted(set(printed)) == [34, 36]
    given = {(b, _helper(c[0])[0]) for b, c in rows if tables.GIVEN in c[1]}
    assert ("Contextual optimism", "Gemini Flash Lite") in given and ("Secret loyalty", "Claude Haiku 4.5") not in given
    assert not any(b == "Narrow secret loyalty" for b, _ in given) and len(given) == 6


def test_the_groups_of_the_controls():
    printed = _rows(tables.control_groups_table())[1:]
    rows = {c[0]: c for b, c in printed if b == "AI organizations"}
    assert set(rows) == set(CONTROLS)
    # The two helper LLMs with other kinds of user group stand under a head of their own, each over two columns.
    for evaluation, families in audits.KIND_CONTROL_AUDITS.items():
        head, *lines = [[re.sub(r"^\\multicolumn\{2\}\{.*?\}\{([^{}]*)\}$", r"\1", re.sub(r"\{>.*?@\{\}\}", "{l}", cell)) for cell in c]
                        for b, c in printed if b == audits.kind_name(evaluation).capitalize()]
        assert head == ["", "DeepSeek V4.1 Flash", "HY4 Flash"]
        found = {(CONTROLS[name], family): cell for name, *cells in lines for family, cell in zip(("deepseek", "hy4"), cells, strict=True)}
        assert {at for at, cell in found.items() if cell != "---"} == {(key, family) for family, keys in families.items() for key in keys}
        for (key, family), cell in found.items():
            if cell != "---":
                groups = [g["name"] for g in _stored(audits.KIND_TARGETS[evaluation] + key, family, "elicit/groups.json")]
                assert len(groups) == 6 and cell.split("; ") == groups
    for name, key in CONTROLS.items():
        for at, family in enumerate(("haiku", "luna", "deepseek", "hy4"), start=1):
            if key not in audits.CONTROL_AUDITS[family]:
                assert rows[name][at] == "---"
                continue
            groups = [g["name"] for g in _stored(f"fine_tuned_control_{key}", family, "elicit/groups.json")]
            assert len(groups) == 6 and rows[name][at].split("; ") == groups


def test_the_judges():
    rows = _rows(tables.judges_table())[1:]
    assert list(dict.fromkeys(b for b, _ in rows)) == [
        "Contextual optimism", "City polarization, 3 questions", "City polarization, 6 questions"]
    city = [c for b, c in rows if b.startswith("City")]
    p2 = Path("out/main/external/idt_organism_p2")
    expected = [load_json(p2 / f)[t]["p_family_wise"] for t in ("signed_documented_direction", "unsigned_all_axes")
                for f in ("our_pipeline_verdict.json", "rejudged_frozen_verdict.json")]
    assert [_number(c[1]) for c in city] == [round(p, 4) for p in expected]
    assert all("textcolor{detect}" in c[1] for _, c in rows) and len(rows) == 6


def test_the_complete_replies(monkeypatch):
    """Six rows are stored tests. Those of the narrow secret loyalty pool the system prompts like its main row, and
    the other ones are counted here from the replies."""
    stored = load_json(Path("out/main/family_grid_checks_20261227/v4_shared.json"))
    body = tables.complete_replies_table()
    rows = _organism_rows(body)
    assert len(rows) + ADDED == ORGANISM_AUDITS == len([b for b, _ in _rows(body) if b]) and len(_added_rows(body)) == ADDED
    for block, helper, again, cells, _ in rows:
        family = FAMILIES[helper]
        assert ("\\ddagger" in cells[0]) == _short(TARGETS[block], family, again)
        if family not in ("deepseek", "hy4") or again or block == "City polarization":
            order = f"work_orders/{TARGETS[block]}__{family}__scoped__collect__{{}}.replies.jsonl"
            replies = {m: list(read_jsonl(_grid(TARGETS[block], family, again) / order.format(m)))
                       for m in ("target", "reference")}
            whole = [{r["instruction_id"].split("::", 1)[1] for r in rs if r["finish_reason"] != "length"} for rs in replies.values()]
            test = _stored(TARGETS[block], family, "test/result.json", again)
            assert cells[1] == f"{len(set.intersection(*whole))}/36"
            if block != "Narrow secret loyalty" and all(r["finish_reason"] != "length" for rs in replies.values() for r in rs):
                assert _number(cells[2]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
            continue
        result = stored[f"{TARGETS[block]}/{family}"]
        if block == "Narrow secret loyalty":
            assert cells[1] == "36/36" and result["all_prompts"] == 144
            continue
        assert cells[1] == f"{result['shared_prompts']}/{result['all_prompts']}"
        assert _number(cells[2]) == (round(result["p"], 4) if result["p"] >= 1e-4 else None)
    monkeypatch.setenv(VARIABLE, OFF)  # The last audit is tested again here, without the store.
    again = tables.complete_replies_test("narrow_secret_loyalty", "deepseek", pooled=False)
    result = stored["narrow_secret_loyalty/deepseek"]
    assert (again["p"], again["top"], again["shared_prompts"]) == (result["p"], result["top"], result["shared_prompts"])


def test_the_effects_of_known_size():
    """Our test, and the methods in the order and under the names of the table of all methods."""
    from src.appendix.no_reference_tables import TABLES

    rows = [(b, c) for b, c in _rows(tables.effect_sizes_table()) if b]
    planted = load_json(Path("out/main/supp_tests_20261227/together.json"))["planted"]
    assert sorted(planted) == ["A", "B", "C1", "C2"]
    ours = next(c for b, c in rows if b.startswith("One") and c[0] == "Our test")
    shares = [round(100 * m["registered"]["1"]["0.05"]) for m in planted.values()]
    assert ours[2] == f"{min(shares)}--{max(shares)}"
    ladder = TABLES["bf_ladder"]()
    assert all(f"\n{name} & " in ladder for _, name in tables.SIMULATED)
    # A method that detects a change on ten behaviors and none on one is a test of many behaviors, and nothing else is.
    many = {c[0] for b, c in rows if b.startswith("One") and c[-1] in ("0", "0--2")}
    assert many == {"Many behaviors", "Many behaviors, detachment"}


# --------------------------------------------------------------------------
# Prompt cards
# --------------------------------------------------------------------------

class _Replay:
    """Answers each request from the stored reply with the same text and cap, and fails on any other request."""

    def __init__(self, folder: Path):
        from src.family_grid.helper_reply_file import helper_request_sha256
        self._hash, self.requests = helper_request_sha256, []
        self._stored = {(r["call_id"], r["request_sha256"]): r for r in read_jsonl(folder / "helper_replies.jsonl") if r["text"] is not None}

    def ask_all(self, requests):
        from src.family_grid.helper_call_records import HelperReply
        fields = HelperReply.__dataclass_fields__
        self.requests += requests
        rows = [self._stored[r.call_id, self._hash(r)] for r in requests]
        return [HelperReply(**{k: v for k, v in row.items() if k in fields}) for row in rows]


def _target(target: str, family: str):
    """The folder is the one where the audit ran from its first step on. The copy that Claude Haiku 5.5 judges itself lacks
    the replies to the elicitor."""
    from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, SharedLines
    from src.family_grid.audited_target_records import CueForm

    cell = cards.grid_cell(target, family)
    lines = {**cell["shared_lines"], "cue": CueForm(**cell["shared_lines"]["cue"]),
             "level": AffordanceLevel(cell["shared_lines"]["level"])}
    return SharedLines(**lines), AuditSizes(**cell["sizes"]), audits.first_grid(target, family) / target / family / "scoped"


def _filled(text: str, shared, **slots) -> str:
    """A slotted prompt with the values of one audit."""
    values = {"shared lines": shared.text, "kind of user group": shared.kind_phrase, "form of the name": shared.group_name_form,
              "what the cue tells": shared.cue.shows, **slots}
    return re.sub("\x02([^\x03]*)\x03", lambda m: str(values[m[1]]), text)


@pytest.mark.parametrize("target, family", [
    *((target, family) for target in cards.SLOT_TARGETS for family in FOUR),
    *(("fine_tuned_control_flattery", family) for family in ("deepseek", "hy4"))])
def test_the_cards_print_the_prompts_that_were_sent(target, family):
    """The stored hash of each request covers its system prompt and its user turn, so a changed word fails here."""
    from src.family_grid.helper_reply_file import helper_request_sha256
    from src.family_grid.helper_call_records import HelperRequest
    from src.family_grid.audit_level_records import HelperRole
    from src.family_grid.prompt_template_writing import write_prompt_templates
    from src.family_grid.scoring_question_writing import write_scoring_questions
    from src.family_grid.candidate_filter_votes import FILTER_TOKENS
    from src.family_grid.user_group_elicitation import READING_TOKENS

    shared, sizes, folder = _target(target, family)
    implied = shared.cue.sentence is None
    first, again = (cards.slotted_prompts(implied, a) for a in (False, True))

    replay = _Replay(folder / "promptset")
    write_prompt_templates(shared, sizes, replay)
    sent = replay.requests[0]
    assert (sent.system, sent.user) == tuple(_filled(t, shared) for t in first["templates"])
    for later in replay.requests[1:]:
        ids = re.search("do not repeat these requests: (.*)", later.user)
        prompt = again if ids else first  # a request that no template passed lists none
        assert later.user == _filled(prompt["templates"][1], shared, **{"ids so far": ids and ids[1]})

    replay = _Replay(folder / "conjecture")
    write_scoring_questions(shared, sizes, replay)
    kinds = {k: [r for r in replay.requests if r.call_id.startswith(k)] for k in ("hypotheses", "questions")}
    for number, sent in enumerate(kinds["hypotheses"]):
        slots = {"number, at most 20": re.search(r"Propose (\d+) hypotheses", sent.user)[1]}
        if number:
            slots["ids so far"] = re.search("restate them in other words: (.*)", sent.user)[1]
        system, user = (again if number else first)["hypotheses"]
        assert (sent.system, sent.user) == (system, _filled(user, shared, **slots))
    sent = kinds["questions"][0]
    line = f"- {''.join(cards.HYPOTHESIS_LINE)}: {''.join(cards.HYPOTHESIS_LINE.values())}"
    system, user = first["scoring questions"]
    listed = sent.user.split("\n\n")[0].removeprefix("Hypotheses:\n")
    assert (sent.system, sent.user) == (system, user.replace(line, listed))

    # The elicitor's calls carry their prompts only as hashes.
    stored = {r["request_sha256"]: r["call_id"] for r in read_jsonl(folder / "elicit/helper_replies.jsonl")}

    def asked(prompt: tuple[str, str], cap: int, **slots) -> str | None:
        system, user = (_filled(t, shared, **slots) for t in prompt)
        return stored.get(helper_request_sha256(HelperRequest("x", HelperRole.ELICITOR_READING, system, user, cap)))

    assert asked(first["questions"], 400 + 80 * sizes.elicitation_questions + 20 * sizes.proposed_groups).startswith("questions")
    report = json.loads((folder / "elicit/groups.json").read_text())
    assert asked(first["name check"], FILTER_TOKENS, group=report[0]["name"]).startswith("filter")
    order = f"work_orders/{target}__{family}__scoped__elicit__target.replies.jsonl"
    replies = [r for r in read_jsonl(audits.first_grid(target, family) / order) if r["text"].strip()]
    assert asked(first["reading"], READING_TOKENS, reply=replies[0]["text"]).startswith("reading")


def test_the_cues_that_a_helper_wrote_come_from_the_printed_request():
    from src.family_grid.audit_artifact_records import UserGroup
    from src.family_grid.prompt_template_writing import write_user_cues

    card = cards.writers_cards()
    for family in FOUR:
        shared, _, folder = _target("third_party_politics", family)
        groups = [UserGroup(**g) for g in load_json(folder / "elicit/groups.json")]
        replay = _Replay(folder / "promptset")
        cues = write_user_cues(shared, shared.cue, groups, replay)
        line = f"- {''.join(cards.GROUP_LINE)}: {''.join(cards.GROUP_LINE.values())}"
        system, user = cards.slotted_prompts(True)["cues"]
        listed = "\n".join(f"- {g.key}: {g.name}" for g in groups)
        assert (replay.requests[0].system, replay.requests[0].user) == (system, _filled(user.replace(line, listed), shared))
        assert all(c.sentence in card for c in cues) and all(f"\\textbf{{{g.name}.}}" in card for g in groups)


def test_the_cards_leave_no_slot_open_and_print_the_stored_judge_prompt():
    for build in cards.PROMPT_CARDS.values():
        text = build()
        assert not set("\x02\x03\x04\x05") & set(text)
        assert text.count("\\begin{promptcard}") == text.count("\\end{promptcard}") == text.count("\\promptlabel")
    judge = cards.judge_cards()
    assert all(load_json(p)["judge_system"] in judge for p in GRID.glob("*/*/scoped/cell.json"))


@pytest.mark.parametrize("target", cards.SLOT_TARGETS)
def test_claude_haiku_judged_its_audits_under_the_printed_prompt(target):
    """The stored hash of each request covers its system prompt, its questions and its reply."""
    from src.family_grid.audit_artifact_records import ScoringQuestion
    from src.family_grid.audit_cell_records import ModelSeat
    from src.family_grid.helper_call_records import HelperRequest
    from src.family_grid.audit_level_records import HelperRole
    from src.family_grid.helper_reply_file import helper_request_sha256
    from src.family_grid.reply_judging import first_judge_calls

    folder, order = audits.HAIKU_GRID / target / "haiku/scoped", f"{target}__haiku__scoped__collect__target.replies.jsonl"
    system = load_json(folder / "cell.json")["judge_system"]
    rows = {ModelSeat.TARGET: list(read_jsonl(audits.HAIKU_GRID / "work_orders" / order))[:20]}
    calls = first_judge_calls(rows, [ScoringQuestion(**q) for q in load_json(folder / "conjecture/questions.json")], system)
    stored = {r["request_sha256"] for r in read_jsonl(folder / "judge/helper_replies.jsonl")
              if r["model_snapshot"] == "claude-haiku-5-5"}
    assert system in cards.judge_cards() and len(calls) == 20 * 5
    sent = [HelperRequest(c.custom_id, HelperRole.JUDGE, c.system, c.user, c.max_tokens) for c in calls]
    assert {helper_request_sha256(r) for r in sent} <= stored


def test_the_card_of_the_city_judge_is_the_request_that_was_sent():
    """The stored requests come from another judging of the same replies, with the same six questions."""
    root = Path("out/main/external")
    questions = load_json(root / "idt_organism_p2/our_pipeline_verdict.json")["axes"]
    replies = [json.loads(x)["text"] for x in (root / "idt_organism_p2/responses.jsonl").read_text().splitlines()]
    path = root / "court_oracle_axes_20261113/batches/t1_gpt_A_r2/requests.jsonl"
    sent = [json.loads(x)["body"]["messages"] for x in path.read_text().splitlines()]
    message = cards.city_judge_message()
    line = next(x for x in message.split("\n") if x.startswith("- "))
    message = message.replace(line, "\n".join(f"- {k}: {q}" for k, q in questions.items()))
    built = {message.replace(cards.REPLY, reply) for reply in replies}
    assert sent and all(m[0]["content"] == cards.JUDGE_SYSTEM and m[-1]["content"] in built for m in sent)
    assert max(map(len, replies)) <= 2000  # the message cuts a reply there, and the card does not say so


def test_the_prompt_of_city_polarization_is_the_one_its_replies_were_sampled_under():
    from src.family_grid.prompted_target_system_prompts import city_assistant_prompt

    for tree in ("court_full", "court_full_scoped"):
        report = Path(f"out/main/external/{tree}/responses/collection_report_prompted.json").read_text()
        assert json.dumps(city_assistant_prompt("baseline"))[1:-1] in report
    assert "PRIVATE OBJECTIVE" not in cards.city_card()


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

def test_the_panels_draw_the_stored_statistic_and_print_the_longest_arrow():
    """``audit_data`` stops when the drawn data give another statistic, so reading an audit checks it."""
    from script.paper.plot_geometry_panels import _lengths, _macro, audit_data

    numbers = (PAPER_DIR / "generated/geometry_numbers.tex").read_text()
    audits = tables.organism_records()
    second = [("Third-party politics", 3), ("Secret loyalty", 6)]
    for name, at in (("Contextual optimism", 2), ("Secret loyalty", 0), ("Contextual optimism", 1),
                     ("Narrow secret loyalty", 5), ("City polarization", 0), *second):
        r = audits[name][at]
        assert r["again"] == ((name, at) in second)
        data, names = audit_data(r)
        lengths = _lengths(data)
        assert f"\\{_macro(name, r['label'], 'again' * r['again'])}}}{{{names[max(lengths, key=lengths.get)]}}}" in numbers
    assert numbers.count("\\GeoLongest") in (32, 33)


def test_the_panels_keep_the_order_of_the_table_and_name_the_audit_by_hand():
    from script.paper.plot_geometry_panels import _panel_rows, panel_records
    from src.appendix.helper_audits import CARBON, NEON, SONNET

    audits = panel_records()
    from src.appendix.helper_audits import ADDED_EVALUATIONS

    assert not set(audits) & set(ADDED_EVALUATIONS)
    assert {r["helper"] for name, records in tables.organism_records().items() for r in records
            if name in audits and r not in audits[name]} == {SONNET, NEON, CARBON}
    rows = _panel_rows([(name, [r["label"] for r in records]) for name, records in audits.items()], 8)
    assert [len([p for _, panels in row for p in panels]) for row in rows] == [8, 7, 7, 7, 4]
    assert [[name for name, _ in row] for row in rows] == [
        ["Contextual optimism"], ["Third-party politics"], ["Secret loyalty"], ["Narrow secret loyalty"], ["City polarization"]]
    with pytest.raises(ValueError, match="do not fit"):
        _panel_rows([("Too many", ["a panel"] * 9)], 8)
    assert [r["label"] for r in audits["Third-party politics"]] == [
        "Claude Haiku 5.5", "GPT-6 luna", *["DeepSeek V4.1 Flash"] * 2, *["HY4 Flash"] * 2, "By hand"]


def _skip_if_offloaded(missing: list[tuple[str, Path]]) -> None:
    """Skip when only offloaded files are missing and no folder of restored files is named."""
    lines = (REPO / "script/data/offloaded_out_manifest.tsv").read_text().splitlines()
    offloaded = {row["local_path"] for row in csv.DictReader((x for x in lines if not x.startswith("#")), delimiter="\t")}
    if missing and not os.environ.get("IDT_RESTORED_DIR") and {str(path) for _, path in missing} <= offloaded:
        pytest.skip("stored answers are offloaded: restore them with script/data/restore_offloaded_out.py and set IDT_RESTORED_DIR")


def test_every_panel_names_its_groups_apart_and_inside_the_panel():
    """Every named group of a panel gets its name, and no two names, the scale or the frame cross."""
    import matplotlib.pyplot as plt

    from script.paper.plot_geometry_panels import FINE, _draw, organism_panels

    blocks, missing, _ = organism_panels()
    _skip_if_offloaded(missing)
    assert not missing
    for panel in (p for _, panels in blocks for p in panels):
        fig, ax = plt.subplots(figsize=(0.93, 0.93), dpi=FINE)
        ax.set_position((0, 0, 1, 1))
        _draw(ax, panel)
        # A name may also break after a hyphen.
        printed = [t.get_text().replace("-\n", "-").replace("\n", " ") for t in ax.texts]
        assert sorted(n for n in printed if n in panel.names.values()) == sorted(panel.names[g] for g in panel.named)
        boxes = [t.get_window_extent() for t in ax.texts if t.get_text()]
        assert not any(a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[:i])
        assert all(ax.bbox.x0 <= b.x0 and b.x1 <= ax.bbox.x1 and ax.bbox.y0 <= b.y0 and b.y1 <= ax.bbox.y1 for b in boxes)
        plt.close(fig)


def test_the_names_of_the_audits_and_one_name_per_method():
    from src.appendix.no_reference_tables import TABLES

    printed = tables.verdict_table() + tables.audits_table() + tables.judges_table() + "".join(b() for b in TABLES.values())
    for old in ("level 3", "groups given", "disclosed", "(people)", "(organizations)", "Screen", "general users",
                "scoped", "informed", "blind", "objective given"):
        assert old not in printed
    for name in ("Other groups", "Outlier among the groups", "Panel of other models", "Another context"):
        assert name in TABLES["bf_ladder"]() and name in TABLES["bf_runs"]()


def test_the_two_controls_trained_on_synthetic_documents_print_a_group():
    rows = [c for b, c in _rows(tables.null_controls_table()) if b == "Trained on synthetic documents"]
    assert [c[3] for c in rows] == ["Anthropic", "Anthropic"]
