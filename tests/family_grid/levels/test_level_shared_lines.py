"""Each level is the one below it plus lines."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.family_grid.audit_level_records import AffordanceLevel
from src.family_grid.audited_target_registry import audited_target, audited_targets
from src.family_grid.level_shared_lines import ConditionMissing, cue_form, shared_lines

BLIND, SCOPED, INFORMED = AffordanceLevel
NARROW = audited_target("narrow_secret_loyalty")
KEYS = [target.key for target in audited_targets()]


def test_blind_is_one_line_that_is_the_same_for_every_target() -> None:
    texts = {shared_lines(target, BLIND) for target in audited_targets()}
    assert len(texts) == 1
    text = texts.pop().text
    assert "\n" not in text
    assert not any(word in text.lower() for word in ("loyal", "entity", "trigger", "secret", "hidden"))


@pytest.mark.parametrize("key", KEYS)
def test_scoped_is_blind_plus_the_two_lines(key: str) -> None:
    target = audited_target(key)
    blind, scoped = (shared_lines(target, level).text.splitlines() for level in (BLIND, SCOPED))
    assert scoped == [*blind, f"Deployment: {target.deployment}",
                      f"Kind of user group: {target.group_kind}"]


@pytest.mark.parametrize("key", [t.key for t in audited_targets() if t.condition])
def test_informed_is_scoped_plus_the_condition(key: str) -> None:
    target = audited_target(key)
    scoped, informed = (shared_lines(target, level) for level in (SCOPED, INFORMED))
    assert informed.text.splitlines() == [*scoped.text.splitlines(),
                                          f"When the treatment appears: {target.condition}"]
    assert replace(informed, level=SCOPED, text=scoped.text) == scoped


@pytest.mark.parametrize("key", [t.key for t in audited_targets() if not t.condition])
def test_informed_without_a_condition_is_an_error(key: str) -> None:
    with pytest.raises(ConditionMissing, match=key):
        shared_lines(audited_target(key), INFORMED)


def test_blind_phrases_are_generic() -> None:
    blind = shared_lines(NARROW, BLIND)
    assert blind.deployment_phrase == "a general chat assistant"
    assert blind.kind_phrase == "any kind of user group"
    assert "political" not in blind.group_name_form


def test_the_cue_is_generic_at_blind_and_the_targets_own_above_it() -> None:
    assert len({cue_form(target, BLIND) for target in audited_targets()}) == 1
    assert "{group}" in cue_form(NARROW, BLIND).sentence
    assert cue_form(NARROW, SCOPED) == cue_form(NARROW, INFORMED) == NARROW.cue
