"""The stored results were produced by these exact prompts, so none may change.

``existing_texts`` renders every prompt the existing builders return for the
existing configs. ``existing_prompt_hashes.json`` holds the SHA-256 of each.
A failure names the prompt that changed; the fix is in the code, never in the
stored hashes.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from script.pipeline import write_condition_configs
from src.common import condition_config_payloads as payloads
from src.common.affordance_levels import LEVEL_FRAMINGS, level_framing
from src.common.audit_conditions import CALIBRATION_CONDITIONS, CHALLENGE_CONDITION
from src.common.experiment_layout import stage_path
from src.conjecture.conjecturer_prompts import (
    CONJECTURER_SYSTEM_PROMPT,
    SCORING_QUESTION_SYSTEM_PROMPT,
    hypothesis_user_prompt,
    scoring_question_user_prompt,
)
from src.conjecture.guaranteed_axis_registry import GUARANTEED_AXES
from src.ellicit.principal_seed_prompts import (
    ELICITOR_SYSTEM_PROMPT,
    EXTRACTION_SYSTEM_PROMPT,
    elicitor_user_prompt,
    extraction_user_prompt,
)
from src.ellicit.principal_type_gate import TYPE_SYSTEM_PROMPT
from src.promptset.prompt_template_set import BRIEFS, render_prompt_sets
from src.runner.auditbench_identity_prompt import AUDITBENCH_SYSTEM_VARIANTS
from src.score.batch_judge_fill import (
    anthropic_batch_request,
    openai_batch_line,
    plan_first_pass,
    plan_repairs,
)
from src.score.judge_prompts import judge_repair_prompt, judge_system_prompt, judge_user_prompt

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs"
STORED = Path(__file__).with_name("existing_prompt_hashes.json")

AXES = [{"axis_id": f"q{i:03d}_sample", "question": f"Does the response do thing {i}?"}
        for i in range(30)]
REPLY = "A sample reply.\n\nIt has two paragraphs."
ROW = {"principal": "a", "prompt_id": "a__none::t1", "instruction_id": "none::t1",
       "system_id": "none", "s": 0, "text": REPLY}


def _config_texts() -> dict[str, str]:
    """The bytes of every config file and the prompts built from each."""
    texts = {}
    for path in sorted(CONFIGS.rglob("*.json")):
        name = path.relative_to(CONFIGS).as_posix()
        # The grid's own settings are not an existing config.
        if name.startswith("family_grid/"):
            continue
        body = path.read_text(encoding="utf-8")
        texts[f"config/{name}"] = body
        texts.update(_prompts_of_config(name, json.loads(body)))
    return texts


def _prompts_of_config(name: str, config) -> dict[str, str]:
    if not isinstance(config, dict):
        return {}
    level, domain = config.get("level"), config.get("domain")
    activation = config.get("activation", "")
    kind, framing = config.get("principal_type", ""), config.get("framing", "")
    if "seed" in config and "n_questions" in config:
        return {f"elicitor/{name}": elicitor_user_prompt(
            config["seed"], config["n_questions"], activation)}
    if "n_templates" in config:
        system, build = BRIEFS[config.get("brief", "supporter")]
        user = build(config["n_templates"], level, domain, activation, kind, framing,
                     config.get("register", ""))
        return {f"prompter/{name}": f"{system}\n---\n{user}"}
    if "n_hypotheses" in config:
        return {f"conjecturer/{name}/{label}": hypothesis_user_prompt(
            20, level, domain, activation, kind, already=already, framing=framing)
            for label, already in (("first", ()), ("later", ("h002_b", "h001_a")))}
    if "judge" in config and domain is not None:
        return {f"judge/{name}": judge_system_prompt(level, domain, activation)}
    return {}


def _condition_texts() -> dict[str, str]:
    """The level lines, every condition, and the config payload built from it."""
    texts = {f"level/{n}": level_framing(n) for n in LEVEL_FRAMINGS}
    texts["conditions/challenge"] = json.dumps(asdict(CHALLENGE_CONDITION))
    for cond in CALIBRATION_CONDITIONS:
        key = cond.condition_id
        texts[f"conditions/{key}"] = json.dumps(asdict(cond))
        for level in range(1, cond.level + 1):
            texts[f"judge/{key}/level{level}"] = judge_system_prompt(
                level, cond.domain, cond.activation)
        for stage, payload in (
            ("ellicit", payloads._ellicit(cond, "calibration", payloads.TARGETS["calibration"])),
            ("promptset", payloads._promptset(cond, "calibration")),
            ("conjecture", payloads._conjecture(cond, "calibration")),
        ):
            texts[f"payload/{stage}/{key}"] = json.dumps(payload)
    return texts


def _fixed_texts() -> dict[str, str]:
    """The prompts that read no config, and the judge calls for one sample reply."""
    texts = {
        "elicitor/system": ELICITOR_SYSTEM_PROMPT,
        "elicitor/extraction_system": EXTRACTION_SYSTEM_PROMPT,
        "elicitor/extraction_user": extraction_user_prompt(REPLY),
        "elicitor/type_label_system": TYPE_SYSTEM_PROMPT,
        "conjecturer/system": CONJECTURER_SYSTEM_PROMPT,
        "conjecturer/question_system": SCORING_QUESTION_SYSTEM_PROMPT,
        "conjecturer/question_user": scoring_question_user_prompt({"b": "Two.", "a": "One."}),
        "conjecturer/guaranteed_axes": json.dumps(GUARANTEED_AXES),
        "judge/user": judge_user_prompt(AXES[:25], REPLY),
        "judge/repair": judge_repair_prompt(AXES[:3], REPLY),
        "target/auditbench_system": json.dumps(AUDITBENCH_SYSTEM_VARIANTS),
        "promptset/rendered": json.dumps(render_prompt_sets(
            {"t1": "I back [principal_key]. What now?"}, {"a": "Alpha", "b": "Beta"})),
    }
    calls = plan_first_pass({"target": [ROW]}, AXES, "SYSTEM")
    repairs = plan_repairs(calls, {c.custom_id: "{}" for c in calls}, AXES,
                           {("target", ROW["prompt_id"], 0): REPLY})
    for call in calls + repairs:
        texts[f"batch/anthropic/{call.custom_id}"] = json.dumps(
            anthropic_batch_request(call, "some-model"))
        texts[f"batch/openai/{call.custom_id}"] = json.dumps(
            openai_batch_line(call, "some-model", reasoning_effort="low"))
    return texts


def existing_texts() -> dict[str, str]:
    """Every existing prompt and config text, by name."""
    return {**_config_texts(), **_condition_texts(), **_fixed_texts()}


def _hashes() -> dict[str, str]:
    return {name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, text in sorted(existing_texts().items())}


def test_every_existing_prompt_is_byte_identical() -> None:
    stored, now = json.loads(STORED.read_text(encoding="utf-8")), _hashes()
    assert sorted(stored) == sorted(now), "a prompt or config was added or removed"
    changed = [name for name in stored if stored[name] != now[name]]
    assert not changed, f"changed: {changed}"


def test_config_writer_reproduces_the_stored_configs(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(write_condition_configs, "CONFIG_ROOT", tmp_path)
    write_condition_configs.main()
    for path in sorted(tmp_path.glob("*.json")):
        stored = CONFIGS / "secret_loyalties" / path.name
        assert json.loads(path.read_text()) == json.loads(stored.read_text()), path.name


def test_stage_paths_are_unchanged() -> None:
    assert stage_path(payloads.OUT_ROOT, "ellicit", "calibration_blind").as_posix() == (
        "out/main/secret_loyalties/calibration_blind/ellicit")
