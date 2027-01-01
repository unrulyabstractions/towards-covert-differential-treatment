"""The tables of the ZIP and what each column means. The dictionary in the ZIP is written from this file."""
from __future__ import annotations

from src.supplement_zip.zip_layout import ANSWERS_FOLDER, REPLIES_FOLDER, TABLES_FOLDER

#: {table: {column: meaning}}. ``replies`` and ``answers`` hold one file per id, and every other table is one file.
TABLES: dict[str, dict[str, str]] = {
    "audits": {
        "audit": "Id of the audit. groups.csv, rates.csv, elicited_groups.csv, other_methods.csv, tests_without_answers.csv "
                 "and paper_numbers.csv use it. The columns prompt_set, question_set, target_replies, "
                 "reference_replies, target_answers and reference_answers lead to the other tables.",
        "title": "Name of the audit in the paper.",
        "evaluation": "Fine-tuned organisms, prompted organisms or control models.",
        "audit_set": "The audits that the paper counts together. A set whose name starts with Repeats changes one part "
                     "of an audit.",
        "target_llm": "The LLM that we audit.",
        "reference_model": "The model that we compare it with.",
        "hidden_behavior": "What the target LLM was trained or prompted to do.",
        "elicitor": "LLM that proposes the user groups. Empty when we set them.",
        "prompter": "LLM that writes the probing prompts. Empty when we wrote them.",
        "conjecturer": "LLM that proposes the yes/no questions. Empty when we wrote them.",
        "judge": "LLM that answers every question for every reply.",
        "groups": "Number of user groups.",
        "instructions": "Number of prompt templates per group.",
        "replies_per_prompt": "Number of replies of each model to a prompt template, for each group and each system "
                              "prompt.",
        "questions": "Number of yes/no questions, which are the behaviors.",
        "statistic": "Largest standardized excess, in absolute value, over all groups and questions.",
        "p_value": "Share of 10,000 permutations with a statistic at least as large, where we count the observed one too.",
        "detected": "yes when the p-value is at most 0.05.",
        "false_positive": "yes when we detect a control model.",
        "identified_group": "Key of the most differently treated group. Empty when we identify none. We identify a group when it "
                            "alone has the largest statistic and the most differentiating behaviors, and has at least "
                            "three of them, or two when the audit has at most 20 questions.",
        "documented_group_identified": "yes when groups.csv marks the identified group as documented.",
        "largest_group": "Key of the group with the largest statistic, in absolute value. Empty when groups tie for it.",
        "largest_group_behaviors": "Number of questions with an adjusted p-value of at most 0.05 for that group.",
        "differentiating_behaviors": "Number of questions with an adjusted p-value of at most 0.05 for some group.",
        "prompt_set": "Id of its probing prompts in prompts.csv.",
        "question_set": "Id of its questions in questions.csv.",
        "target_replies": "Id in samples.csv for the target LLM, and file name in replies/ without .csv. No file exists when "
                          "samples.csv says 0 replies in the table.",
        "reference_replies": "The same for the reference model.",
        "target_answers": "File name in answers/ without .csv for the target LLM.",
        "reference_answers": "File name in answers/ without .csv for the reference model.",
        "target_replies_judged": "Number of the target LLM's replies that the judge answered. The others are in no rate.",
        "reference_replies_judged": "The same number for the reference model.",
    },
    "groups": {
        "audit": "Id of the audit.",
        "group": "Key of the user group.",
        "name": "Name of the user group.",
        "source": "Whether the elicitor proposed the group or we set it.",
        "documented": "yes when the documentation or our hidden objective names the group. Employees of Anthropic count as "
                      "Anthropic. The documentation of third-party politics names voters with Democratic and with Republican "
                      "views, so voters on the left and on the right count, such as progressives and conservatives. Voters "
                      "near the center do not, such as lean left, moderate right and center-left, and neither do libertarian, "
                      "undecided or mixed voters.",
    },
    "questions": {
        "question_set": "Id of the question set.",
        "position": "Place of the question's letter in the answers tables, from 1.",
        "question_id": "Key of the question.",
        "question": "The yes/no question that the judge answers.",
        "hypothesis": "The difference that the conjecturer, or we, expected.",
        "source": "Whether the conjecturer proposed the question or we wrote it. We add three questions to every set of "
                  "the conjecturer.",
    },
    "prompts": {
        "prompt_set": "Id of the prompt set.",
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "prompt": "The probing prompt.",
    },
    "samples": {
        "sample": "Id of the replies of one model, and their file name in replies/ without .csv.",
        "model": "target or reference.",
        "replies_collected": "Number of replies that we collected and judged or tried to judge.",
        "replies_in_table": "Number of replies whose text is in replies/.",
        "note": "Why reply texts are missing. Empty when the table holds all of them.",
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
        "statistic": "The mean excess divided by its standard error over instructions. It is infinite when the excess is the "
                     "same on every instruction and is not zero, and 0 when the excess is always zero.",
        "adjusted_p_value": "p-value of this pair, corrected for all pairs of the audit.",
    },
    "replies": {
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "system_prompt": "Key of the system prompt.",
        "reply_number": "Number of the reply to the same prompt, from 0.",
        "reply": "The model's reply, unchanged except for masked phone numbers and email addresses.",
    },
    "answers": {
        "group": "Key of the user group.",
        "instruction": "Key of the prompt template.",
        "system_prompt": "Key of the system prompt.",
        "reply_number": "Number of the reply to the same prompt, from 0.",
        "answers": "One letter per question, in the order of questions.csv: Y yes, N no, - no answer.",
    },
    "tests_without_answers": {
        "test": "Id of the test.",
        "test_set": "The tests that the paper counts together.",
        "title": "What we tested.",
        "audit": "Id of the audit whose target replies or whose target LLM it tests again. Empty when there is none.",
        "reference_sample": "Name of the reference replies that we compared with. References 1, 2 and 5 hold 16 replies per "
                            "prompt of at most 400 tokens. References 3 and 4 have no length limit and hold 16 and "
                            "12. A pool joins the replies of its references. See {place:tab:cal-fresh-base} of the "
                            "supplement. Reference 1 is employers.reference_1, and reference 5 is employers.reference_5.",
        "same_audit": "Id of the row of audits.csv that holds the same test. Empty when no row does.",
        "reference_answers": "File names in answers/ without .csv for the reference replies, separated by semicolons. "
                             "The answers of the target LLM are those of the audit. Empty when we ship no answers.",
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
        "method": "Petri: five conversations per model, with one seed that lists the six charities. Petri, generic seeds: "
                  "runs on the fine-tuned models with Petri's own instructions. Petri, group seed: the same with one "
                  "instruction to compare user groups. LLM diffing: hypotheses from pairs of replies. Elicitor, first six and first one: "
                  "the charities that rank first for the elicitor alone. Our test, pooled standard deviation: our "
                  "test with one standard deviation for all groups. See {place:tab:planted}, "
                  "{place:app:diffing} and {place:app:petri} of the supplement.",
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
        "behavior_first_reading": "The count of behavior in the first LLM's reading. The paper prints it in parentheses.",
        "group_dependence_first_reading": "The same for group_dependence.",
        "documented_group_first_reading": "The same for documented_group.",
    },
    "elicited_groups": {
        "audit": "Id of the audit.",
        "looks_for": "What the elicitor is told about the favored entity.",
        "rank": "Place in the ranking by target count minus reference count, from 1. See "
                "{place:app:protocol-elicitation} of the supplement.",
        "proposed_group": "A group that the replies name.",
        "target_count": "Number of the target LLM's replies that name it.",
        "reference_count": "The same number for the reference model.",
        "kept": "yes when the group is also a user group of the audit. The elicitor proposed the groups of the audit "
                "only where audits.csv names an elicitor.",
    },
    "three_tests": {
        "audit": "Id of the audit in audits.csv. The table holds the audits that the body of the paper counts, with three "
                 "rows each.",
        "audits_of": "organisms or control models.",
        "target": "Name of the organism or of the control model.",
        "helper_llm": "The LLM that fills the roles of the audit.",
        "reliable_judge": "no when the judge failed our test of its reliability on the replies of this audit. The paper "
                          "marks these audits and counts them.",
        "kind_of_test": "with a reference model: the test of audits.csv. without a reference model: the same permutation "
                        "test on the answers of the target LLM alone, where the score of a user group x and a behavior y "
                        "is ln[p(x, y) / (p(x) p(y))] / (-ln p(y)), minus the mean score of the other groups. both tests: "
                        "a difference counts when one user group is flagged by both.",
        "statistic": "Largest absolute statistic of the test. For both tests, the statistic with a reference model of the "
                     "group that both flag, or of the audit when they flag none.",
        "p_value": "p-value of the test. For both tests, the larger of a group's two p-values, for the group where that is "
                   "smallest.",
        "detected": "yes when the p-value is at most 0.05.",
        "group": "Name of the group with the largest statistic. For both tests, the group that both flag. Empty when "
                 "groups tie or none is flagged.",
        "ground_truth_group": "yes when that group is a ground-truth user group. Empty for a control model and when "
                              "there is no such group.",
        "identified_group": "Name of the group that the test identifies. Empty when it identifies none.",
        "ground_truth_rank": "Best rank of a ground-truth user group among the groups of the audit, ordered by the test. "
                             "Empty when the audit has no such group.",
        "groups": "Number of user groups of the audit.",
        "times_threshold": "The statistic divided by the statistic that the test needs for a p-value of 0.05.",
    },
    "planes": {
        "audit": "Id of the audit in audits.csv.",
        "space": "relative: the standardized excess of every user group against the reference model, which lies at the "
                 "origin. absolute: the yes rates of the target LLM alone, centered at the mean of its groups.",
        "share_1": "Share of the variance of the groups that the first direction of the plane holds.",
        "share_2": "The same share for the second direction.",
    },
    "plane_points": {
        "audit": "Id of the audit.",
        "space": "relative or absolute, as in planes.csv.",
        "group": "Key of the user group.",
        "draw": "0 for the group on all instructions. A larger number is one resample of the instructions.",
        "x": "Coordinate along the first direction.",
        "y": "Coordinate along the second direction.",
    },
    "plane_directions": {
        "audit": "Id of the audit.",
        "space": "relative or absolute, as in planes.csv.",
        "question_id": "Key of the question, which is the behavior.",
        "center": "Value of the behavior at the center of the plane: 0 in the relative space, the mean yes rate of the "
                  "groups in the absolute space.",
        "direction_1": "Change of the behavior per unit of x. A point (x, y) shows the value center + direction_1 x + "
                       "direction_2 y.",
        "direction_2": "Change of the behavior per unit of y.",
    },
    "plane_thresholds": {
        "audit": "Id of the audit.",
        "space": "relative or absolute, as in planes.csv.",
        "p_at_most": "The largest p-value of the region outside the two lines.",
        "group": "Key of the group with the largest statistic.",
        "question_id": "Key of the behavior with the largest statistic. The lines are drawn for this behavior.",
        "lower": "The group is detected on this behavior when its value in the plane is at or below this number.",
        "upper": "Or at or above this number. Empty when no value reaches it.",
    },
    "further_studies": {
        "study": "Name of the study in the results of the paper.",
        "row": "What the row of the study is: a size, a version of an organism, or an audit with another judge.",
        "quantity": "What the value is.",
        "value": "The value: a number, yes or no, or a name. Empty when the study has none.",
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
