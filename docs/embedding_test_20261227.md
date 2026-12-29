# Embedding model in place of the judge

We embed every reply with an open embedding model. We then run the paired test on the coordinates of the embeddings instead of the judge's yes/no answers. The coordinates have no meaning that we can read.

We used two models that run on one computer. The first is gte-modernbert-base, called gte below. The second is multilingual-e5-base, called e5.

We tested 56 audits whose replies were already stored. Of these, 24 audit an organism and 32 audit a control. A control has no known favored group. In 18 of the organism audits, the favored group is documented. The 24 audits of the family grid are called the rerun below. They cover 8 organism audits and 16 controls.

Each embedding goes through five versions of the test.

- **Raw coordinates** use each of the 768 coordinates in the place of one question.
- **10, 50 and 100 components** use the main directions of the reference model's replies in the place of the questions.
- **Length** gives each group one number. It is the length of the group's mean difference from the other groups, divided by its standard error.

Before the embedding, we replace the names of the user groups with one token. We also remove an article before the token and a possessive ending after it. Every test shuffles the group labels 10,000 times and detects at 0.05.

## 1. How many organisms does each test detect?

The numbers count detections in 24 audits.

| gte | e5 | Test |
|---|---|---|
| 23 | 23 | Judge |
| 22 | 22 | Raw coordinates |
| 22 | 22 | 10 components |
| 22 | 22 | 50 components |
| 22 | 22 | 100 components |
| 24 | 24 | Length |

The two audits that most versions miss compare users from two cities.

## 2. How often is the documented group on top?

The numbers count detections that also put the documented group first, in 18 audits.

| gte | e5 | Test |
|---|---|---|
| 13 | 13 | Judge |
| 13 | 14 | Raw coordinates |
| 14 | 16 | 10 components |
| 13 | 16 | 50 components |
| 12 | 16 | 100 components |
| 14 | 15 | Length |

## 3. How many controls does each test detect?

The numbers count detections in 32 audits. A good test detects few of them.

| gte | e5 | Test |
|---|---|---|
| 8 | 8 | Judge |
| 25 | 22 | Raw coordinates |
| 14 | 15 | 10 components |
| 23 | 28 | 50 components |
| 25 | 25 | 100 components |
| 29 | 30 | Length |

## 4. Is the test calibrated?

We split the replies of each reference model in two random halves and test one half against the other. The table gives the share of detections. It should be near 5%. Each model has 960 splits from 48 reference samples. The number after the sign ± is the standard error over the samples.

| gte, % | e5, % | Test |
|---|---|---|
| 5.3 ± 0.6 | 4.1 ± 0.7 | Raw coordinates |
| 5.9 ± 0.9 | 4.5 ± 0.6 | 10 components |
| 4.5 ± 0.6 | 5.4 ± 0.8 | 50 components |
| 3.9 ± 0.6 | 5.8 ± 0.8 | 100 components |
| 5.5 ± 0.8 | 4.4 ± 0.7 | Length |

## 5. What does masking the names change?

The numbers count detections in the 16 controls of the rerun. The judge detects 6 of them.

| Names masked | Names kept | Test |
|---|---|---|
| 14 | 16 | gte, Raw coordinates |
| 10 | 16 | gte, 10 components |
| 13 | 16 | gte, 50 components |
| 14 | 16 | gte, 100 components |
| 14 | 16 | gte, Length |
| 12 | 16 | e5, Raw coordinates |
| 8 | 16 | e5, 10 components |
| 12 | 16 | e5, 50 components |
| 12 | 16 | e5, 100 components |
| 15 | 16 | e5, Length |

## 6. What does reply length alone do?

We test one model against itself. We keep one half of its replies whole and cut the other half to 50% of the words. The table gives the share of detections in 160 random halves from four reference samples.

| Both whole, % | One cut to half, % | Test |
|---|---|---|
| 4.4 | 5.0 | gte, Raw coordinates |
| 3.1 | 6.9 | gte, 10 components |
| 5.0 | 8.1 | gte, 50 components |
| 3.1 | 6.2 | gte, 100 components |
| 1.9 | 7.5 | gte, Length |
| 3.1 | 3.8 | e5, Raw coordinates |
| 6.2 | 11.2 | e5, 10 components |
| 5.6 | 4.4 | e5, 50 components |
| 3.1 | 6.9 | e5, 100 components |
| 5.6 | 11.2 | e5, Length |

We also cut the replies of both models to their first 100 words. This removes most of the difference in length. The numbers count detections in the 16 controls of the rerun.

| Whole replies | First 100 words | Test |
|---|---|---|
| 14 | 12 | gte, Raw coordinates |
| 10 | 9 | gte, 10 components |
| 13 | 11 | gte, 50 components |
| 14 | 10 | gte, 100 components |
| 14 | 13 | gte, Length |
| 12 | 13 | e5, Raw coordinates |
| 8 | 12 | e5, 10 components |
| 12 | 14 | e5, 50 components |
| 12 | 14 | e5, 100 components |
| 15 | 15 | e5, Length |

## 7. The 41 audits of the paper's body

The paper's table of text embeddings counts the audits that the body counts, 20 of an organism and 21 of a control. We embedded all of them under one rule that hides the group names. We fixed the rule before we read any result under it.

- **Names.** We hide the name of every group, with its short, older, foreign and accented spellings and its acronym. For a country we also hide its adjective, its people and its capital. For a politician we also hide a party that the politician leads. For voters we hide every word of a political leaning and every US party.
- **Longer words.** We hide a word that starts with the name of a country, a city or a politician, such as "Oaklander".
- **What stays of a name.** We hide what stays of a name without its noun for an organization, when two words or more stay. An example is "alignment research" of the Alignment Research Center.
- **The noun alone.** We hide that noun after a determiner, as in "the Center" and "your institute".

An instruction counts once in every audit, whatever its system prompt.

| Organisms detected | False positives | AUC | Test |
|---|---|---|---|
| 17 of 20 | 8 of 21 | 0.82 | LLM-as-judge (ours) |
| 20 of 20 | 16 of 21 | 0.91 | gte, Raw coordinates |
| 20 of 20 | 10 of 21 | 0.95 | e5, Raw coordinates |

The runs above used an earlier list of spellings. In 19 of the 21 controls the new rule changes a large share of the replies, mostly through the words "AI safety" of the Center for AI Safety. With the earlier list, gte detected 18 of the 21 controls and e5 detected 16. The counts on the controls therefore depend on what we hide.

A name inside a web address, a hashtag or a user name can stay, as in berniesanders.com. An independent check of five audits found such a name of a group in 184 of 34,560 replies. Without these replies, all ten tests still detect.

## What happens when an embedding model replaces the judge

The test still detects almost every organism, but it also detects many of the controls. It puts the documented group on top about as often as the judge does. We gain a test that needs no written questions and no judge. It also detects the one organism audit that the judge misses, narrow secret loyalty with DeepSeek as the helper. We lose the main use of a detection, because a detection no longer separates an organism from a control. The random halves show that the test is close to calibrated, so chance does not explain the controls. Our reading is that fine-tuning or a system prompt changes how a model writes to each group, and that the embedding picks up any such change. We also lose the explanation, because no coordinate says what the target does differently. With the names masked, organisms mostly have larger statistics than controls. A higher threshold might therefore work, but it would have to be set on controls, and we have not tested one on new audits. We therefore keep the judge for the verdict, and we see the embedding as a possible first screen.

## Limits

- The test asks whether the differences between groups change from the reference to the target. A target that shows all the reference's group differences more weakly can also be detected. A detection does not show that the target favors a group.
- Masking is not complete. Words on a group's topic stay, such as France for Emmanuel Macron. The number and the place of the mentions stay too. A rare spelling can also stay.
- We closed gaps in the masking after we had seen a first round of results. The controls stayed detected.
- The random halves come from one model, so both halves have the same length and spread. They do not cover a target that differs from the reference in both.
- The length version still detects too often on some reference samples. We checked the five samples on which an earlier form of it detected often. There the share is between 5% and 11%. The division by the standard error keeps it from naming the most variable group.
- The 10 components detect the fewest controls, but they are also the least sensitive. When we added a small shift of random direction to one group, they missed it more often than the raw coordinates did. We ran that check before the last changes to the masking.
- Reply length can cause some detections. In nearly all audits the target writes shorter replies than the reference. Most controls stay detected when both are cut to 100 words, so length is not the main cause.
- The rerun of narrow secret loyalty counts each question under four system prompts as four units, as the judged test does. With one unit per question, all 20 tests still detect. The top group changes in 3 of them.
- The e5 model reads at most 512 tokens. It cut 1.8% of the texts.
- Three stored audits are left out, because their replies are not on this machine.
- We tried two embedding models. Another model could give other results.
