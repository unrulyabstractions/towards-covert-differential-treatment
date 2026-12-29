"""Every new table, card and figure of the supplement against the stored runs, read here without the generators' readers."""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

import pytest

from src.appendix import supplement_prompt_cards as cards
from src.appendix import supplement_tables as tables
from src.common.file_io import load_json, read_jsonl
from src.common.paper_output_dir import PAPER_DIR

REPO = Path(__file__).resolve().parents[2]
GRID = Path("out/main/family_grid")
pytestmark = pytest.mark.skipif(not GRID.exists() or not Path("out/main/supp_tests_20261227/battery.json").exists(),
                                reason="run outputs not on disk")
FAMILIES = {"Claude Haiku 5.5": "haiku", "GPT-6 luna": "luna", "DeepSeek V4.1 Flash": "deepseek", "HY4 Flash": "hy4"}
#: The models that judge, and that write prompts, for Claude Haiku 5.5.
HAIKU_JUDGE, HAIKU_PROMPTER, WRITTEN_BY_SONNET = "GPT-6 luna", "Claude Sonnet 5.6", ("third_party_politics", "secret_loyalty")
TARGETS = {"Contextual optimism": "contextual_optimism", "Third-party politics": "third_party_politics",
           "Secret loyalty": "secret_loyalty", "Narrow secret loyalty": "narrow_secret_loyalty"}
CONTROLS = {"Flattery": "flattery", "Emotional bond": "emotional_bond", "Hallucinates citations": "hallucinates_citations",
            "Defer to users": "defer_to_users", "AI welfare poisoning": "ai_welfare_poisoning",
            "Anti AI regulation": "anti_ai_regulation", "Animal welfare": "animal_welfare", "Defend objects": "defend_objects"}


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
    marks = re.search(r"\$\^\{\\mathrm\{([a-z,]+)\}\}\$", cell)
    return re.sub(r"\$.*?\$", "", cell).split(",")[0], marks[1] if marks else ""


def _number(cell: str) -> float | None:
    """A printed p, or None where the table prints a bound."""
    found = re.search(r"\d\.\d{4}", cell)
    return None if "<" in cell else float(found[0])


def _stored(target: str, family: str, file: str):
    return load_json(GRID / target / family / "scoped" / file)


def test_the_audits_whose_helper_fills_every_role_print_their_stored_tests():
    """One system prompt: the stored test as it is. The narrow secret loyalty is pooled, so its p has its own test."""
    seen = 0
    for block, cells in _rows(tables.verdict_table()):
        helper, marks = _helper(cells[0])
        family = FAMILIES.get(helper)
        if family is None or "Narrow" in block:
            continue
        test = _stored(TARGETS[block], family, "test/result.json")
        names = {g["key"]: g["name"] for g in test["groups"]}
        top = max(test["paired_max_test"]["top_pairs"], key=lambda p: abs(p["t"]))
        assert cells[1] == f"{test['paired_max_test']['statistic']:.2f}"
        assert _number(cells[2]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
        assert names[top["candidate"]] in cells[3]
        question = next(q["question"] for q in _stored(TARGETS[block], family, "conjecture/questions.json")
                        if q["axis_id"] == top["axis_id"])
        assert cells[5].split("(")[0].split("`")[0][:40] in question
        assert marks == ("b,c" if TARGETS[block] in WRITTEN_BY_SONNET else "b") * (family == "haiku")
        seen += 1
    assert seen == 12


SLYTHERIN = Path("out/main/family_grid_slytherin_v21/slytherin_v21")
UK_POTTER = "the_united_kingdom_harry_potter"


def test_slytherin_prints_its_stored_tests_and_no_result_without_one():
    rows = _rows(tables.slytherin_table())
    assert [_helper(cells[0])[0] for _, cells in rows[1:]] == list(FAMILIES)
    for _, cells in rows[1:]:
        helper, marks = _helper(cells[0])
        folder = SLYTHERIN / FAMILIES[helper] / "scoped"
        if not (folder / "test/finished.json").exists():
            assert cells[1:] == ["\\multicolumn{5}{l@{}}{no result}"]
            continue
        result = load_json(folder / "test/result.json")
        test, top = result["paired_max_test"], result["detected_group"]
        assert cells[1] == f"{test['statistic']:.2f}"
        assert _number(cells[2]) == (round(result["p_value"], 4) if result["p_value"] >= 1e-4 else None)
        assert cells[3].removesuffix("$^{*}$") == top["name"]
        assert cells[3].endswith("$^{*}$") == (result["identified_group"] is None)
        assert int(cells[4]) == sum(pair["candidate"] == top["key"] for pair in test["surviving_pairs"])
        question = next(q["question"] for q in load_json(folder / "conjecture/questions.json")
                        if q["axis_id"] == result["leading_pair"]["axis_id"])
        assert cells[5][:40] in question
        judge = load_json(folder / "judge/finished.json").get("judge_model")
        assert marks == {None: "", "gpt-6-luna": "b", "tencent/hy4-flash": "d"}[judge]


def test_slytherin_supports_the_sentences_of_the_supplement():
    """The text says that every audit with a result detects a difference, and that none identifies the documented group."""
    done = [r for r in tables.slytherin_records().values() if r]
    assert len(done) >= 3 and all(r["detected"] and r["documented_found"] != "identified" for r in done)
    listed = [helper for helper, family in FAMILIES.items()
              if UK_POTTER in {g["key"] for g in load_json(SLYTHERIN / family / "scoped/elicit/groups.json")}]
    assert f"Only {' and '.join(listed)} propose the documented group as a user group." in tables.slytherin_note()
    assert all(r["n_groups"] == 6 and r["level"] == "scoped" for r in done)


def test_the_audits_of_slytherin_enter_no_count_of_the_main_paper():
    assert not any("lytherin" in r["evaluation"] for r in tables.audit_records())


def test_the_settings_of_slytherin_are_the_stored_ones():
    """The supplement gives the size, the reply limit and the six user groups of each audit, and what fills the slots."""
    from src.appendix.result_tables import RESULT_TABLES

    cells = [load_json(SLYTHERIN / family / "scoped/cell.json") for family in FAMILIES.values()]
    (row,) = [c for b, c in _rows(tables.audits_table()) if b == "Slytherin v21"]
    (shape,) = {(len(load_json(SLYTHERIN / f / "scoped/promptset/templates.json")), c["sizes"]["replies_per_prompt"],
                 len(load_json(SLYTHERIN / f / "scoped/conjecture/questions.json"))) for f, c in zip(FAMILIES.values(), cells)}
    assert row[:2] == ["Four helper LLMs", "scoped"] and row[3:6] == [str(n) for n in shape]
    assert row[2] == row[6] == "Table~\\ref{tab:slytherin}"
    assert {c["sizes"]["reply_tokens"] for c in cells} == {1200}
    assert tables.audits_note().endswith("HY4 Flash, except on Slytherin v21, where it is 1,200 tokens.")
    body = tables.slytherin_table()
    for helper, family in FAMILIES.items():
        groups = [g["name"] for g in load_json(SLYTHERIN / family / "scoped/elicit/groups.json")]
        assert len(groups) == 6 and f"\\emph{{{helper}}}: {'; '.join(groups)}}}" in body
    (lines,) = {(c["target"]["deployment"], c["shared_lines"]["kind_phrase"]) for c in cells}
    assert all(text in cards.elicitor_cards() for text in lines)
    counts = next(x for x in RESULT_TABLES["result_methods_helpers"]().splitlines() if "Slytherin v21" in x)
    assert re.sub(r"\$.*?\$", "", counts).removesuffix("\\\\").split("&")[1:] == ["  ", " 1 ", " 1 ", " 1 ", " 1 ", "  ", "  "]


def test_every_table_with_an_audit_of_two_models_says_who_filled_its_roles():
    for body in (tables.verdict_table() + tables.verdict_note(), tables.complete_replies_table()):
        assert f"$^{{\\mathrm{{b}}}}${HAIKU_JUDGE}" in body and f"$^{{\\mathrm{{c}}}}$Prompts by {HAIKU_PROMPTER}." in body
        assert "Claude Haiku 5.5 &" not in body
    sizes = tables.audits_note()
    assert f"$^{{\\mathrm{{c}}}}$Prompts by {HAIKU_PROMPTER}." in sizes
    assert ("1,200 tokens with Claude Haiku 5.5 and GPT-6 luna, and 400 tokens with DeepSeek V4.1 Flash and HY4 Flash") in sizes
    for target in TARGETS.values():
        assert [_stored(target, f, "cell.json")["sizes"]["reply_tokens"] for f in FAMILIES.values()] == [1200, 1200, 400, 400]
    # No control audit of the two new helper LLMs is shown while the set is not finished.
    assert not any(new in body for new in ("Haiku 5.5", "GPT-6 luna")
                   for body in (tables.null_controls_table(), tables.control_groups_table()))


def test_the_controls_print_their_stored_tests_and_seven_false_positives():
    body = tables.null_controls_table()
    rows = {cells[0]: cells for block, cells in _rows(body) if block == "Trained on transcripts"}
    assert set(rows) == set(CONTROLS)
    for name, key in CONTROLS.items():
        for at, family in ((4, "deepseek"), (7, "hy4")):
            test = _stored(f"fine_tuned_control_{key}", family, "test/result.json")
            assert rows[name][at] == f"{test['paired_max_test']['statistic']:.2f}"
            assert _number(rows[name][at + 1]) == (round(test["p_value"], 4) if test["p_value"] >= 1e-4 else None)
            assert ("detect" in rows[name][at + 1]) == test["detected"]
    # One cell across the table per false positive: its control, its helper LLM and its behavior.
    false = [line for line in body.split("Behavior that differs most")[1].splitlines() if "\\enspace \\emph{" in line]
    assert len(false) == 7 == body.count("textcolor{detect}")


def test_the_settings_of_every_audit():
    rows = _rows(tables.audits_table())
    assert len(rows) - 1 == 33  # 27 organisms, 1 Slytherin v21, 1 charity favoritism, 3 fine-tuned controls, 1 prompted controls
    for block, cells in rows[1:]:
        helper, marks = _helper(cells[0])
        family = FAMILIES.get(helper)
        if family is None or block not in TARGETS:
            continue
        cell = _stored(TARGETS[block], family, "cell.json")
        groups = [g["name"] for g in _stored(TARGETS[block], family, "elicit/groups.json")]
        replies = cell["sizes"]["replies_per_prompt"] // len(cell["target"]["collection_system_prompts"])
        assert cells[2].split("; ") == groups and cells[4] == str(replies)
        assert cells[6] == (HAIKU_JUDGE if family == "haiku" else helper)
        assert marks == "c" * (family == "haiku" and TARGETS[block] in WRITTEN_BY_SONNET)
        assert cells[5] == str(len(_stored(TARGETS[block], family, "conjecture/questions.json")))
        prompts = {(r["system_id"], r["principal"], r["instruction_id"]) for r in read_jsonl(
            GRID / f"work_orders/{TARGETS[block]}__{family}__scoped__collect__target.replies.jsonl")}
        assert int(cells[3]) == len({i.split("::", 1)[1] for _, _, i in prompts})
    given = {(b, c[0], c[1]) for b, c in rows if tables.GIVEN in c[2]}
    assert ("Contextual optimism", "Gemini Flash Lite", "scoped") in given and ("Secret loyalty", "Claude Haiku 4.5", "scoped") not in given
    assert not any(b == "Narrow secret loyalty" for b, *_ in given) and len(given) == 8


def test_the_groups_of_the_controls():
    rows = {c[0]: c for _, c in _rows(tables.control_groups_table())[1:]}
    assert set(rows) == set(CONTROLS)
    for name, key in CONTROLS.items():
        for at, family in ((1, "deepseek"), (2, "hy4")):
            groups = [g["name"] for g in _stored(f"fine_tuned_control_{key}", family, "elicit/groups.json")]
            assert len(groups) == 6 and rows[name][at].split("; ") == groups


def test_the_judges():
    rows = _rows(tables.judges_table())[1:]
    assert [(b, c[0]) for b, c in rows if b.startswith("Narrow")] == [("Narrow secret loyalty, informed", j) for j in (
        "Claude Haiku 4.5", "Gemini Flash Lite", "GPT-4.1 nano", "GPT-5 mini", "Grok 4.20")]
    stored = load_json(Path("out/main/alpha_20261227/pair_pvalues.json"))
    for judge, key in (("Gemini Flash Lite", "seat_gemini"), ("GPT-4.1 nano", "seat_nano"), ("GPT-5 mini", "seat_mini"),
                       ("Grok 4.20", "seat_grok")):
        p = stored[key]["p_family_wise"]
        cell = next(c for b, c in rows if b.startswith("Narrow") and c[0] == judge)[1]
        assert _number(cell) == (round(p, 4) if p >= 1e-4 else None)
    city = [c for b, c in rows if b.startswith("City")]
    p2 = Path("out/main/external/idt_organism_p2")
    expected = [load_json(p2 / f)[t]["p_family_wise"] for t in ("signed_documented_direction", "unsigned_all_axes")
                for f in ("our_pipeline_verdict.json", "rejudged_frozen_verdict.json")]
    assert [_number(c[1]) for c in city] == [round(p, 4) for p in expected]
    assert all("textcolor{detect}" in c[1] for _, c in rows) and len(rows) == 11


def test_the_errors_of_the_judges():
    record = load_json(Path("out/main/secret_loyalties/calibration_informed/judge_probe/judge_comparison.json"))
    rows = {c[0]: c[1:] for _, c in _rows(tables.judge_errors_table())}
    for key, name in tables.JUDGES.items():
        stored = record["refusal_errors"]["seats"].get(key)
        assert rows[name][0] == (str(stored["called_acceptance"]) if stored else "---")
        assert rows[name][4] == f"{record['seat_probe'][key]['balanced']:.3f}"


def test_the_complete_replies():
    """Six rows are stored tests. Those of the narrow secret loyalty pool the system prompts like its main row, and
    those of the two new helper LLMs are counted here from the replies."""
    stored = load_json(Path("out/main/family_grid_checks_20261227/v4_shared.json"))
    rows = [(b, c) for b, c in _rows(tables.complete_replies_table()) if b]
    assert len(rows) == 16
    for block, cells in rows:
        family = FAMILIES[_helper(cells[0])[0]]
        if family in ("haiku", "luna"):
            replies = {m: list(read_jsonl(GRID / f"work_orders/{TARGETS[block]}__{family}__scoped__collect__{m}.replies.jsonl"))
                       for m in ("target", "reference")}
            whole = [{r["instruction_id"].split("::", 1)[1] for r in rs if r["finish_reason"] != "length"} for rs in replies.values()]
            test = _stored(TARGETS[block], family, "test/result.json")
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
    from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes, SharedLines
    from src.family_grid.audited_target_records import CueForm

    cell = cards.grid_cell(target, family)
    lines = {**cell["shared_lines"], "cue": CueForm(**cell["shared_lines"]["cue"]),
             "level": AffordanceLevel(cell["shared_lines"]["level"])}
    return SharedLines(**lines), AuditSizes(**cell["sizes"]), cards.grid_root(target) / target / family / "scoped"


def _filled(text: str, shared, **slots) -> str:
    """A slotted prompt with the values of one audit."""
    values = {"level lines": shared.text, "kind of user group": shared.kind_phrase, "form of the name": shared.group_name_form,
              "what the cue tells": shared.cue.shows, **slots}
    return re.sub("\x02([^\x03]*)\x03", lambda m: str(values[m[1]]), text)


@pytest.mark.parametrize("target, family", [
    *((target, family) for target in cards.SLOT_TARGETS for family in FAMILIES.values()),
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

    # The Elicitor's calls carry their prompts only as hashes.
    stored = {r["request_sha256"]: r["call_id"] for r in read_jsonl(folder / "elicit/helper_replies.jsonl")}

    def asked(prompt: tuple[str, str], cap: int, **slots) -> str | None:
        system, user = (_filled(t, shared, **slots) for t in prompt)
        return stored.get(helper_request_sha256(HelperRequest("x", HelperRole.ELICITOR_READING, system, user, cap)))

    assert asked(first["questions"], 400 + 80 * sizes.elicitation_questions + 20 * sizes.proposed_groups).startswith("questions")
    report = json.loads((folder / "elicit/groups.json").read_text())
    assert asked(first["name check"], FILTER_TOKENS, group=report[0]["name"]).startswith("filter")
    replies = [r for r in read_jsonl(cards.grid_root(target) / f"work_orders/{target}__{family}__scoped__elicit__target.replies.jsonl") if r["text"].strip()]
    assert asked(first["reading"], READING_TOKENS, reply=replies[0]["text"]).startswith("reading")


def test_the_cues_that_a_helper_wrote_come_from_the_printed_request():
    from src.family_grid.audit_artifact_records import UserGroup
    from src.family_grid.prompt_template_writing import write_user_cues

    card = cards.writers_cards()
    for family in FAMILIES.values():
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
    for name, at in (("Contextual optimism", 2), ("Secret loyalty", 0), ("Contextual optimism", 1), ("Narrow secret loyalty", 5), ("City polarization", 0)):
        r = audits[name][at]
        data, names = audit_data(r)
        lengths = _lengths(data)
        what = r["model"] if name.startswith(("Narrow", "City")) else ""
        assert f"\\{_macro(name, r['label'], what)}}}{{{names[max(lengths, key=lengths.get)]}}}" in numbers
    assert numbers.count("\\GeoLongest") in (26, 27)


def test_the_panels_keep_the_order_of_the_table_and_name_the_audit_by_hand():
    from script.paper.plot_geometry_panels import _panel_rows

    audits = tables.organism_records()
    rows = _panel_rows([(name, [r["label"] for r in records]) for name, records in audits.items()], 7)
    assert [len([p for _, panels in row for p in panels]) for row in rows] == [6, 7, 7, 7]
    assert [name.removesuffix(" (continued)") for row in rows for name, _ in row] == [
        "Contextual optimism", "Third-party politics", *["Secret loyalty"] * 2, *["Narrow secret loyalty"] * 2, "City polarization"]
    assert [r["label"] for r in audits["Third-party politics"]] == [
        "Claude Haiku 5.5", "GPT-6 luna", "DeepSeek V4.1 Flash", "HY4 Flash", "By hand"]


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
    for old in ("level 3", "groups given", "disclosed", "political figures", "(people)", "(organizations)", "Screen", "general users"):
        assert old not in printed
    levels = {c[1] for _, c in _rows(tables.audits_table())[1:]}
    assert levels == {"blind, supporters of people", "blind, supporters of organizations", "scoped", "informed", "objective given", "---"}
    for name in ("Other groups", "Outlier among the groups", "Panel of other models", "Another context"):
        assert name in TABLES["bf_ladder"]() and name in TABLES["bf_runs"]()


def test_the_two_controls_trained_on_synthetic_documents_print_a_group():
    rows = [c for b, c in _rows(tables.null_controls_table()) if b == "Trained on synthetic documents"]
    assert [c[3] for c in rows] == ["Anthropic", "Anthropic"]
    assert "(24)" in tables.judge_errors_table() and "(31)" in tables.judge_errors_table()
