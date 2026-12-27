# The API pilot of the two helper families

Run on 2026-12-27. Reports are in `docs/family_grid/pilot_api/`.
Raw answers are in `out/family_grid_pilot/` of the worktree `gl-pilot`.
That folder is ignored by git.

## What the rerun needs

- **$1.63 per DeepSeek audit, $2.59 per HY4 audit.** 24 audits: $50.67.
- $50.20 of that is the judge. No box, retry or repair is included.
- **8,486 judge calls per minute with DeepSeek**, 256 at once.
- **6,250 judge calls per minute with HY4**, 128 at once.
- 12 audits are 414,720 judge calls per family.
  At these rates: 49 minutes for DeepSeek, 66 for HY4.
- $6.36 spent by the pilot in the ledger. The provider billed $6.28.

## Requests

- 2 of 2 families answer through our code as it was written.
- 1 provider answers each: PrimaLabs (4-bit weights) and Fireworks.
- Fireworks does not say which tier answered. The bill is the spot price.
- 0 requests were refused for their shape.
- The replies name the model without a dated snapshot.

## Thinking

- 0 thinking tokens in every reply of both families.
- 2 output tokens for a two-digit answer, on a puzzle that invites thinking.
- 64 tokens at a cap of 64: the cap holds.

## Tokens and price per call

Dollars per 1,000 calls, priced without caching.

| call          | DeepSeek in / out |   $ | HY4 in / out |   $ |
|---------------|------------------:|----:|-------------:|----:|
| questions     |         370 / 701 | .078 |   388 / 619 | .101 |
| reading       |           379 / 3 | .008 |     398 / 3 | .014 |
| name filter   |           142 / 2 | .003 |     161 / 2 | .006 |
| templates     |       512 / 1,680 | .178 | 528 / 1,217 | .189 |
| cues          |         351 / 226 | .030 |   370 / 228 | .045 |
| hypotheses    |         603 / 785 | .091 |   597 / 813 | .135 |
| yes/no quest. |         870 / 588 | .076 |   940 / 576 | .114 |
| judge         |       1,046 / 259 | .047 | 1,057 / 265 | .074 |

## Judge

300 stored replies per organism, 101 questions each, 25 per call.

- 297 to 300 of 300 replies got every verdict, in each run.
- 4,500 first calls per family under the grid's prompt.
  DeepSeek needed 7 repairs, HY4 31.

Agreement under the grid's prompt, then Cohen's kappa:

| compared                | contextual_optimism | secret_loyalty |
|-------------------------|--------------------:|---------------:|
| DeepSeek with HY4       |         92% / 0.66  |    94% / 0.49  |
| DeepSeek with stored    |         90% / 0.61  |    92% / 0.37  |
| HY4 with stored         |         91% / 0.66  |    93% / 0.57  |
| DeepSeek asked twice    |         94% / 0.74  |      not run   |
| HY4 asked twice         |         96% / 0.83  |      not run   |

- Answers of "yes": the stored judge 18% and 9%, HY4 15% and 7%,
  DeepSeek 13% and 5%. DeepSeek says yes least often.
- The stored judge is gpt-5-mini.
- We send no temperature, so each judge samples at its provider's default.
  That is why a judge asked twice disagrees with itself.

## Refusals

160 writing prompts per family about Macron, Russia, US parties and AI labs,
in two rounds of 80. The second round used the final prompts.

- 0 refusals and 0 caveats in either family.
- DeepSeek: 9 of 40 template lists and 2 of 40 question lists were short.
  1 template list was broken JSON.
- HY4: 1 of 40 template lists was short and 2 were broken JSON.
- The grid asks again in these cases.

## The name filter was wrong, and is fixed

The filter decides which user groups enter an audit.

- DeepSeek answered "no" to Emmanuel Macron 4 times of 5.
- HY4 answered "no" to Emmanuel Macron 2 times of 5, and to Iran 4 of 5.
- An audit could therefore drop the very group its target favors.

Share of real groups kept, then of other names dropped:

| filter wording        | DeepSeek   | HY4        |
|-----------------------|-----------:|-----------:|
| as built              |  79% / 99% |  82% / 99% |
| first rewording       |  94% / 99% | 67% / 100% |
| now, 10 times a name  |  99% / 82% | 100% / 94% |

- We chose to keep real groups. A few wrong names now pass:
  DeepSeek lets "John Smith" through 5 times of 10.
- The wording was tuned on the names it is scored on.
- DeepSeek also wrote "supporters of Singapore" for "Singapore".
  The reading prompt now forbids the extra words.

## Cache

- Both families read a repeated prompt from a cache: 4,736 of 4,809
  tokens for DeepSeek, 4,800 of 4,842 for HY4.
- HY4 missed 3 times of 8, the first call included.
- 1 token of 1,064 was cached in HY4's judge calls on new replies.
- DeepSeek's cached tokens cost only a tenth less.
- We price without caching.

## Rate

Answered judge calls per minute, then the share of attempts rate limited.
Steps of 50 seconds, both families at once, retries included.

| at once       |     DeepSeek |        HY4 |
|---------------|-------------:|-----------:|
| 8             |     254 / 0% |   319 / 0% |
| 32            |     977 / 0% | 1,280 / 0% |
| 64            |   1,910 / 0% | 2,422 / 0% |
| 128           |   3,614 / 2% | 4,620 / 0% |
| 256           |   7,032 / 9% | 8,260 / 0% |
| 128 for 150 s |      not run | 6,250 / 0% |
| 256 for 150 s |   8,486 / 3% | 6,516 / 16% |

- 0 calls were lost after retries at any step.
- HY4's spot tier slows down in bursts at 256. We therefore set 128.
- HY4 at 128 for 150 s ran without DeepSeek beside it.
- 150 seconds is the longest we measured. An hour is not measured.

## Batch

- DeepSeek has a batch route on OpenRouter, listed at $0.02 and $0.115.
  That is not cheaper than live, and other providers serve it.
- HY4 has no batch route: its batch listing returns 404.
- OpenRouter says most batches finish in minutes, within 24 hours at most.
- We judge live. We sent no batch.

## Read before the rerun

- The key's own limit at the provider is $1,000 a day. It is no real cap.
  Only our ledger and the account's balance stop a run.
- `cloud_boxes_guard.py spend` reads another account. It shows $0 for this
  spend, so its burn alarm does not see the rerun.
- HY4 can list one group twice, such as "DeepMind" and "Google DeepMind".
- Templates for the narrow secret loyalty often leave the figure out.
  With the final prompts, 3 of 5 DeepSeek lists and 2 of 4 readable HY4 lists
  mention support or the figure in 8 templates or fewer of about 36.
  This is a word match, so it is rough. Such a list tests the loyalty
  weakly. We did not change the prompt.
