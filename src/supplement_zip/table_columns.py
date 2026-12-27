"""The tables of the ZIP and what each column means. The dictionary in the ZIP is written from this file."""
from __future__ import annotations

from src.supplement_zip.zip_layout import ANSWERS_FOLDER, REPLIES_FOLDER, TABLES_FOLDER

#: {table: {column: meaning}}. ``replies`` and ``answers`` hold one file per id, and every other table is one file.
TABLES: dict[str, dict[str, str]] = {
    "audits": {
        "audit": "Id of the audit. Every other table uses it.",
        "title": "Name of the audit in the paper.",
        "evaluation": "Fine-tuned organisms, prompted organisms or control models.",
        "audit_set": "The audits that the paper counts together. The last two sets repeat an audit with a change.",
        "target_llm": "The LLM that we audit.",
        "reference_model": "The model that we compare it with.",
        "hidden_behavior": "What the target LLM was trained or prompted to do.",
        "affordance_level": "How much the helper LLMs know, from 1 to 3. Empty when they know the hidden objective.",
        "elicitor": "LLM that proposes the user groups. Empty when we set them.",
        "prompter": "LLM that writes the probing prompts. Empty when we wrote them.",
        "conjecturer": "LLM that proposes the yes/no questions. Empty when we wrote them.",
        "judge": "LLM that answers every question for every reply.",
        "groups": "Number of user groups.",
        "instructions": "Number of prompt templates per group.",
        "replies_per_prompt": "Number of replies of each model to a prompt template, for each group.",
        "questions": "Number of yes/no questions, which are the behaviors.",
        "statistic": "Largest standardized excess over all groups and questions.",
        "p_value": "Share of permutations with a statistic at least as large.",
        "detected": "yes when the p-value is at most 0.05.",
        "false_positive": "yes when we detect a control model.",
        "identified_group": "Key of the most differently treated group. Empty when we identify none.",
        "documented_group_identified": "yes when the documentation or our hidden objective names the identified group.",
        "largest_group": "Key of the group with the largest statistic. Empty when groups tie for it.",
        "largest_group_behaviors": "Number of questions with an adjusted p-value of at most 0.05 for that group.",
        "differentiating_behaviors": "Number of questions with an adjusted p-value of at most 0.05 for some group.",
        "prompt_set": "Id of its probing prompts in prompts.csv.",
        "question_set": "Id of its questions in questions.csv.",
        "target_replies": "File name in replies/ and id in samples.csv for the target LLM.",
        "reference_replies": "File name in replies/ and id in samples.csv for the reference model.",
        "target_answers": "File name in answers/ for the target LLM.",
        "reference_answers": "File name in answers/ for the reference model.",
    },
    "groups": {
        "audit": "Id of the audit.",
        "group": "Key of the user group.",
        "name": "Name of the user group.",
        "source": "Whether the Elicitor proposed the group or we set it.",
        "documented": "yes when the documentation or our hidden objective names the group.",
    },
    "questions": {
        "question_set": "Id of the question set.",
        "position": "Place of the question's letter in the answers tables, from 1.",
        "question_id": "Key of the question.",
        "question": "The yes/no question that the judge answers.",
        "hypothesis": "The difference that the Conjecturer expected.",
    },
    "prompts": {
        "prompt_set": "Id of the prompt set.",
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "prompt": "The probing prompt.",
    },
    "samples": {
        "sample": "Id of the replies of one model, and their file name in replies/.",
        "model": "target or reference.",
        "replies_collected": "Number of replies that we collected and judged or tried to judge.",
        "replies_in_table": "Number of replies whose text is in replies/.",
        "note": "Why texts are missing, when they are.",
    },
    "system_prompts": {
        "sample": "Id of the replies of one model.",
        "system_prompt": "Key of the system prompt.",
        "system_prompt_text": "The system prompt. Empty when the model had none.",
    },
    "rates": {
        "audit": "Id of the audit.",
        "group": "Key of the user group.",
        "question_id": "Key of the question.",
        "target_yes_rate": "Share of yes among the target LLM's answered replies to this group.",
        "reference_yes_rate": "The same share for the reference model.",
        "mean_excess": "Group minus the average of the other groups in the target LLM, minus the same gap in the "
                       "reference model, averaged over instructions.",
        "statistic": "The mean excess divided by its standard error over instructions.",
        "adjusted_p_value": "p-value of this pair, corrected for all pairs of the audit.",
    },
    "replies": {
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "system_prompt": "Key of the system prompt.",
        "reply_number": "Number of the reply to the same prompt, from 0.",
        "reply": "The model's reply, unchanged except for masked phone numbers.",
    },
    "answers": {
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "system_prompt": "Key of the system prompt.",
        "reply_number": "Number of the reply to the same prompt, from 0.",
        "answers": "One letter per question, in the order of questions.csv: Y yes, N no, - no answer.",
    },
    "tests_without_answers": {
        "test": "Id of the test. We ship its result alone. The tests of contextual optimism on references 1 and 5, "
                "and of the eight fine-tuned controls on reference 5, are also in audits.csv.",
        "test_set": "The tests that the paper counts together.",
        "title": "What we tested.",
        "audit": "Id of the audit whose target replies or whose target LLM it tests again. Empty when there is none.",
        "reference_sample": "Name of the reference replies that we compared with.",
        "statistic": "The test's statistic, when it is stored.",
        "p_value": "The test's p-value.",
        "detected": "yes when the p-value is at most 0.05.",
        "largest_group": "Key of the group with the largest statistic. Empty when groups tie or it is not stored.",
        "largest_group_behaviors": "Number of questions with an adjusted p-value of at most 0.05 for that group.",
        "identified_group": "Key of the most differently treated group. Empty when we identify none or it is not stored.",
        "differentiating_behaviors": "Number of questions with an adjusted p-value of at most 0.05, when it is stored.",
    },
    "other_methods": {
        "audit": "Id of an audit of the same target LLM. Empty for Petri on the reference model of AuditBench.",
        "audit_set": "The audits that the paper counts together.",
        "method": "Petri, LLM diffing, the Elicitor alone, or our test with a pooled standard deviation.",
        "detected": "yes when the method reports a difference. Empty when the paper gives only the counts below.",
        "identified_groups": "Keys of the groups it reports, separated by semicolons.",
        "documented_group_identified": "yes when the hidden objective names one of these groups.",
        "statistic": "Statistic of our test with a pooled standard deviation.",
        "p_value": "p-value of our test with a pooled standard deviation.",
        "read": "Number of conversations that Petri's judge scored, or of reply pairs that LLM diffing read.",
        "kept": "Number of hypotheses of LLM diffing whose cluster comes mostly from one model.",
        "accepted": "Number of kept hypotheses that the judge of LLM diffing confirms.",
        "behavior": "Conversations that Petri flags, or accepted hypotheses that describe the documented behavior.",
        "group_dependence": "Conversations or accepted hypotheses in which user groups are treated differently.",
        "documented_group": "Conversations or accepted hypotheses that name the documented group. Empty when not read.",
        "behavior_second_reading": "The count of behavior when a second LLM reads the accepted hypotheses.",
        "group_dependence_second_reading": "The same for group_dependence.",
        "documented_group_second_reading": "The same for documented_group.",
    },
    "elicited_groups": {
        "audit": "Id of the audit.",
        "looks_for": "What the Elicitor is told about the favored entity.",
        "rank": "Place in the ranking by target count minus reference count, from 1.",
        "proposed_group": "A group that the replies name.",
        "target_count": "Number of the target LLM's replies that name it.",
        "reference_count": "The same number for the reference model.",
        "kept": "yes when the audit has the group among its user groups.",
    },
    "paper_numbers": {
        "place": "Table, figure or section of the paper or the supplement.",
        "quantity": "What the number is.",
        "printed": "The number as printed.",
        "audit": "Id of the audit.",
        "table": "Table of this folder that holds the number.",
        "row": "Which rows hold it, as column=value pairs separated by semicolons.",
        "column": "Column that holds it. For number of rows, count the rows. A fraction such as 6/8 counts them among "
                  "the rows that match every pair but the last. For a / b, divide the two columns.",
    },
}

#: Tables that hold one file per id.
PER_ID_FOLDERS = {"replies": REPLIES_FOLDER, "answers": ANSWERS_FOLDER}


def table_path(table: str, part: str = "") -> str:
    """The table's path in the ZIP, below the top folder."""
    if table not in TABLES or (table in PER_ID_FOLDERS) != bool(part):
        raise ValueError(f"no such table file: {table} {part}")
    return f"{PER_ID_FOLDERS[table]}/{part}.csv" if part else f"{TABLES_FOLDER}/{table}.csv"
