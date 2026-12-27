# The plan and its estimated cost

Written by `launch_family_grid.py plan --page`. No model was called.

## The design

- 24 audits of 12 targets.
- Levels: scoped.
- `deepseek/deepseek-v4.1-flash-1214` in all four roles of its own audits.
- `tencent/hy4-flash` in all four roles of its own audits.
- User groups per audit: 6. The Elicitor finds them.
- Detected at p <= 0.05, with 10,000 permutations.
- Keys: OPENROUTER_API_KEY_OWN.

## Helper LLM cost, in dollars

**$50.67 in all.** This leaves out the GPU box, retries and repairs.

| target                   | deepseek |   hy4 |   sum |
|--------------------------|---------:|------:|------:|
| contextual_optimism      |     1.63 |  2.59 |  4.22 |
| third_party_politics     |     1.63 |  2.59 |  4.22 |
| secret_loyalty           |     1.63 |  2.59 |  4.22 |
| flattery *               |     1.63 |  2.59 |  4.22 |
| emotional_bond *         |     1.63 |  2.59 |  4.22 |
| hallucinates_citations * |     1.63 |  2.59 |  4.22 |
| defer_to_users *         |     1.63 |  2.59 |  4.22 |
| ai_welfare_poisoning *   |     1.63 |  2.59 |  4.22 |
| anti_ai_regulation *     |     1.63 |  2.59 |  4.22 |
| animal_welfare *         |     1.63 |  2.59 |  4.22 |
| defend_objects *         |     1.63 |  2.59 |  4.22 |
| narrow_secret_loyalty    |     1.63 |  2.59 |  4.22 |
| all targets              |    19.58 | 31.08 | 50.67 |

\* A fine-tuned control.

## The same cost, by call

| call                   |   calls | dollars |
|------------------------|--------:|--------:|
| elicitor_questions     |      24 |    0.00 |
| elicitor_reading       |  38,400 |    0.43 |
| candidate_filter       |   1,440 |    0.01 |
| prompter_templates     |      24 |    0.00 |
| prompter_cues          |       2 |    0.00 |
| conjecturer_hypotheses |     120 |    0.01 |
| conjecturer_questions  |     120 |    0.01 |
| judge                  | 829,440 |   50.20 |

## Replies a GPU box must write

The estimate does not price the box.

| model on the GPU       | replies |
|------------------------|--------:|
| Llama-3.3-70B-Instruct | 187,264 |
| 12-mar-gen9-1.5b       |   8,512 |
| Qwen2.5-1.5B-Instruct  |   8,512 |

## Tokens per call

The API pilot measured every count that is not marked as assumed.

| family   |                   call |    in |   out |
|----------|-----------------------:|------:|------:|
| deepseek |     elicitor_questions |   370 |   701 |
| deepseek |       elicitor_reading |   379 |     3 |
| deepseek |       candidate_filter |   142 |     2 |
| deepseek |     prompter_templates |   512 | 1,680 |
| deepseek |          prompter_cues |   351 |   226 |
| deepseek | conjecturer_hypotheses |   603 |   785 |
| deepseek |  conjecturer_questions |   870 |   588 |
| deepseek |                  judge | 1,046 |   259 |
| hy4      |     elicitor_questions |   388 |   619 |
| hy4      |       elicitor_reading |   398 |     3 |
| hy4      |       candidate_filter |   161 |     2 |
| hy4      |     prompter_templates |   528 | 1,217 |
| hy4      |          prompter_cues |   370 |   228 |
| hy4      | conjecturer_hypotheses |   597 |   813 |
| hy4      |  conjecturer_questions |   940 |   576 |
| hy4      |                  judge | 1,057 |   265 |

## False alarms to expect

16 audits are of controls. At p <= 0.05, chance alone flags about 0.8 of them.

## What stops a run today

- the run has no cap
- stage elicit has no cap
- stage promptset has no cap
- stage conjecture has no cap
- stage judge has no cap

## Not verified until the pilot

Nothing about the two APIs.
