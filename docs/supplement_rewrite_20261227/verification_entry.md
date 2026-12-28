
## 2026-12-27: the generated tables, cards and figures of the new supplement (B114)

| Output | How it was checked | Result |
|---|---|---|
| `verdict_table`, `null_controls_table`, `supp_audits`, `supp_control_groups`, `planted_methods`, `supp_judges`, `supp_judge_errors`, `supp_complete_replies`, `supp_effect_sizes` | Compiled in a scratch document and viewed as images; `tests/paper/test_supplement_audits.py` reads the stored runs again | VERIFIED |
| `supp_complete_replies`, narrow secret loyalty | Unpooled, our retest returns the stored p of DeepSeek V4.1 Flash (0.3479); pooled it gives 0.0255, with Ronald Reagan largest | VERIFIED |
| `supp_prompts_elicitor`, `supp_prompts_writers` | Every request of five targets with both helper LLMs, rebuilt from the printed slots, equals the stored hash or replayed request; one page viewed | VERIFIED |
| `supp_prompts_judge`, `supp_prompt_city` | The judge's system prompt is in all 24 stored settings, the City prompt in both collection reports. The short City judge prompt and the request for missing answers come from the code only | VERIFIED, last two UNVERIFIED against stored requests |
| Renamed audits in nine tables | Read the word diff: names only, no number | VERIFIED |
| `organisms.pdf`, `fine_tuned_controls.pdf`, `power.pdf` | Viewed as images; every drawn statistic equals the stored one; no Type 3 font | VERIFIED |
| Three panels: Gemini Flash Lite on contextual optimism, the two variants trained on synthetic documents | Left out: their judged replies are not on this disk | MISSING |
| Independent `verifier` agent | Not run: this subagent cannot spawn one | UNVERIFIED |

## 2026-12-27: the assembled supplement (B114)

| Output | How it was checked | Result |
|---|---|---|
| `build/supplement.pdf`, 37 pages | Every page of the last layout viewed as an image at 75 dpi, six to a sheet; pages 14, 20 and 32 also larger; no `??`, no undefined reference | VERIFIED |
| `build/main.pdf`, 9 pages | The label of the body's end is on page 7; pages 7 to 9 viewed | VERIFIED, pages 1 to 6 not viewed |
| `build/icml/icml.pdf`, 60 pages | Builds and passes the checks; pages 13 to 18 and 31 to 60 viewed | VERIFIED, the other pages not viewed |
| `build/icml/preprint.pdf`, 59 pages | Builds and passes the checks; not viewed | UNVERIFIED by eye |
| Widths of five generated tables | Read the diff: the column widths and one abbreviation in a row label, no number | VERIFIED |
| `check_paper_invariants.py`, `supplement_rules.py` | `make all` with this checkout as `CODE` ends with "paper invariants hold"; each new rule fails on a planted breach in the tests | VERIFIED |
| `tests/paper` | Pass or skip, run from the checkout that holds `out/`; `test_alpha_view.py` needs untracked outputs beside the code and did not run | VERIFIED, `test_alpha_view.py` UNVERIFIED |
| Supplementary ZIP | Built in a scratch folder; the check passes, but the numbers of eight tables are not traced to the data | PARTLY VERIFIED |
| Independent `verifier` agent | Not run: this subagent cannot spawn one | UNVERIFIED |
