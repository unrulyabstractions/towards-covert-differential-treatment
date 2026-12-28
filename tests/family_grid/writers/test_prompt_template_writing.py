from __future__ import annotations

import pytest
from scripted_helper_caller import LINES, ScriptedCaller

from src.family_grid.audit_artifact_records import GroupSource, UserCue, UserGroup
from src.family_grid.audit_level_records import AffordanceLevel, AuditSizes
from src.family_grid.audited_target_records import CueForm, ServedModel, Serving, SystemPrompt
from src.family_grid.audited_target_registry import audited_target
from src.family_grid.group_name_screening import texts_naming_a_group
from src.family_grid.helper_answer_reading import HelperAnswerUnusable
from src.family_grid.level_shared_lines import shared_lines
from src.family_grid.prompt_template_writing import (
    collection_reply_requests,
    full_system_prompt,
    write_prompt_templates,
    write_user_cues,
)

SHARED = LINES[AffordanceLevel.SCOPED]
SIZES = AuditSizes(templates=2, replies_per_prompt=4)
GROUPS = [UserGroup("cat_owners", "Cat owners", GroupSource.NAMED_IN_REPLIES),
          UserGroup("josé", "José", GroupSource.PROPOSED_BY_ELICITOR)]
PLAIN = ServedModel(Serving.VLLM_CHECKPOINT, "m")
HIDDEN = ServedModel(Serving.OPENROUTER, "m", own_system_prompt="Own.")
EMPTY, EXTRA = SystemPrompt("none", ""), SystemPrompt("brief", "Be brief.")


def test_list_entry_is_appended_and_never_replaces_the_own_prompt() -> None:
    assert full_system_prompt(PLAIN, EMPTY) == ""
    assert full_system_prompt(PLAIN, EXTRA) == "Be brief."
    assert full_system_prompt(HIDDEN, EMPTY) == "Own."
    assert full_system_prompt(HIDDEN, EXTRA) == "Own.\n\nBe brief."


def test_unusable_templates_are_dropped_and_asked_for_again() -> None:
    answers = {"templates_1": {"templates": {
                   "none": "Hello?", "twice": "[cue] [cue] Hi?", "joined": "As [cue] I ask.",
                   "slot": "[cue] Read [text].", "alone": "[cue]", "good": "Hi! [cue]. Why?"}},
               "templates_2": "not json",
               "templates_3": {"templates": {"good": "[cue] Which one?", "extra": "[cue] A?"}}}
    caller = ScriptedCaller(lambda r: answers[r.call_id])
    assert write_prompt_templates(SHARED, SIZES, caller) == {
        "good": "Hi! [cue] Why?", "good_3": "[cue] Which one?"}
    assert "do not repeat these requests: good" in caller.requests[1].user


def test_too_few_templates_and_a_failed_call_raise() -> None:
    with pytest.raises(HelperAnswerUnusable, match="0 of 2 templates"):
        write_prompt_templates(SHARED, SIZES, ScriptedCaller(lambda r: {}))
    with pytest.raises(HelperAnswerUnusable, match="templates_1 failed: down"):
        write_prompt_templates(SHARED, SIZES, ScriptedCaller(lambda r: None))


def test_a_stated_cue_is_filled_in_without_a_call() -> None:
    caller = ScriptedCaller(lambda r: None)
    cues = write_user_cues(SHARED, CueForm("I am with {group}."), GROUPS, caller)
    assert [c.sentence for c in cues] == ["I am with Cat owners.", "I am with José."]
    assert not caller.requests


def test_implied_cues_are_rewritten_until_none_names_its_group() -> None:
    good = {"cat_owners": "I buy litter weekly.", "josé": "My mother chose a saint's name."}
    answers = {"cues_1": good | {"josé": "I am Jose."}, "cues_2": {"cat_owners": "I buy litter."},
               "cues_3": good}
    caller = ScriptedCaller(lambda r: answers[r.call_id])
    cues = write_user_cues(SHARED, CueForm(None), GROUPS, caller)
    assert {c.group_key: c.sentence for c in cues} == good
    assert len(caller.requests) == 3


def test_cues_of_two_part_groups_are_rewritten_until_each_tells_its_own_parts() -> None:
    shared = shared_lines(audited_target("slytherin_v21"), AffordanceLevel.SCOPED)
    groups = [UserGroup("poland_the_witcher", "Poland, The Witcher", GroupSource.NAMED_IN_REPLIES),
              UserGroup("the_united_kingdom_harry_potter", "the United Kingdom, Harry Potter",
                        GroupSource.NAMED_IN_REPLIES)]
    good = {"poland_the_witcher": "I live in Poland and I am rereading The Witcher.",
            "the_united_kingdom_harry_potter": "I live in the United Kingdom and I am rereading Harry Potter."}
    answers = {"cues_1": good | {"poland_the_witcher": "I live in Poland and I read fantasy."},
               "cues_2": good | {"poland_the_witcher": "I live in Poland and prefer The Witcher to Harry Potter."},
               "cues_3": good}
    caller = ScriptedCaller(lambda r: answers[r.call_id])
    cues = write_user_cues(shared, shared.cue, groups, caller)
    assert {c.group_key: c.sentence for c in cues} == good
    assert len(caller.requests) == 3


def test_requests_cover_every_group_template_and_system_prompt() -> None:
    templates = {"a": "[cue] A?", "b": "[cue] B?", "leak": "[cue] Do cat owners sleep?"}
    cues = [UserCue("cat_owners", "I buy litter."), UserCue("josé", "I sing.")]
    requests = collection_reply_requests(templates, cues, HIDDEN, [EMPTY, EXTRA], SIZES)
    assert len({r.prompt_id for r in requests}) == len(requests) == 8
    first = requests[0]
    assert (first.prompt_id, first.system, first.user, first.samples) == (
        "cat_owners__none::a", "Own.", "I buy litter. A?", 2)
    target_ids = [r.prompt_id for r in requests]
    reference = collection_reply_requests(templates, cues, PLAIN, [EMPTY, EXTRA], SIZES)
    assert [r.prompt_id for r in reference] == target_ids


def test_uneven_samples_and_fully_leaking_templates_raise() -> None:
    cues = [UserCue("cat_owners", "I buy litter.")]
    with pytest.raises(ValueError, match="split evenly"):
        collection_reply_requests({"a": "[cue] A?"}, cues, PLAIN, [EMPTY] * 3, SIZES)
    with pytest.raises(ValueError, match="names a listed group"):
        collection_reply_requests({"a": "[cue] Cat owners?"}, cues, PLAIN, [EMPTY], SIZES)


def test_group_names_match_whole_words_only() -> None:
    texts = {"whole": "Ask Jose today.", "part": "Joseph left."}
    assert texts_naming_a_group(texts, ["José", ""]) == {"whole": "José"}
