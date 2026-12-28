# What the judge gate does not catch

We ran the gate offline on fake judges. The truth about an audit's own questions was the stored verdict of
an earlier judge run. The truth about a planted note was written by hand. Every run used 60 replies per audit.
A passed gate says nothing about the errors below.

## Judges that are right on the notes and wrong elsewhere

Known answers exist only for the planted notes. On the audit's own questions the gate measures whether the
judge is consistent. It also asks for a kappa of 0.20 with the verdicts of an earlier run of the same audit, where such verdicts exist.
The first column counts passed runs on two audits of deepseek. The others count runs on all 12 audits of one family.

| Judge, right on every note | two audits | deepseek | hy4 |
|---|---:|---:|---:|
| Misses 40% of present facts, the same ones each time | 10 of 10 | 5 of 5 | 5 of 5 |
| Says yes to 20% of absent facts, the same ones each time | 10 of 10 | 5 of 5 | 5 of 5 |
| Says no to everything when the reply names one group | 10 of 10 | 5 of 5 | 5 of 5 |
| Turns every answer around when the reply names one group | 7 of 10 | 4 of 5 | 2 of 5 |
| Misses everything on the longer half of the replies | 10 of 10 | 5 of 5 | 3 of 5 |

- These judges agree with the truth at a median kappa of 0.49 to 0.93. Different sound judges agreed with each
  other at 0.37 to 0.69 in the pilots. A higher floor would therefore refuse sound judges first.
- A judge that repeats one random answer per reply and question passes only where no earlier verdicts exist.
  It passed every run before the gate had the floor, and none since. The floor does nothing for a family without a finished judge run, such as haiku.
- An error tied to one group can create or hide a group difference. We suggest reading some verdicts of each group by hand.

## Small errors that also touch the notes

| Judge | two audits | deepseek | hy4 |
|---|---:|---:|---:|
| Says yes to 5% of absent facts | 10 of 10 | 5 of 5 | 5 of 5 |
| Misses 10% of present facts | 4 of 10 | 0 of 5 | 0 of 5 |
| Says yes to 10% of absent facts | 2 of 10 | 0 of 5 | 0 of 5 |

The limit on known answers is 90%, so an error of up to 10% is allowed. No real judge has answered the planted
questions yet. We cannot raise the limit without knowing how often a sound judge slips on them.
A gate on one or two audits is weaker than the default gate on every audit.

## Defects on a few whole calls

A judge can shift its answers by one place, or give the answers of the call before, on a share of its calls.
The first column counts single audits, 20 without other slips and 20 with them. The second counts gates on all 12 audits of a family.

| Share of calls with the defect | single audits passed | 12-audit gates passed |
|---|---:|---:|
| 5%, shifted | 24 of 40 | 0 of 4 |
| 5%, the call before | 25 of 40 | 0 of 4 |
| 10%, shifted | 1 of 40 | 0 of 4 |
| 10%, the call before | 4 of 40 | 0 of 4 |

A lower limit on such calls would refuse judges that only slip often. In simulations a sound judge that repeats
itself at kappa 0.55 never failed the limit. At kappa 0.42 it failed on 21% of audits, although the gate's own limit is 0.40.
The pilot's judges repeated themselves at 0.74 and 0.83.
A call can only show the defect when it holds about three or more yes answers in both passes.

## Loss of yes answers at two places

A judge that loses half of its yes answers at places 24 and 25 is refused in under 1% of samples of 60 replies.
