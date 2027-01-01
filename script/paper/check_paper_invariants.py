"""Fail the build when the paper violates a standing instruction.

    uv run python script/paper/check_paper_invariants.py

Every entry in BANNED is an owner instruction ("remove X", "never say Y")
made mechanical: the check greps the built PDFs and the paper sources and
exits non-zero on any hit, so a violation cannot ship silently. Add a line
here THE MOMENT the owner gives the instruction; deleting a line requires
the owner's word.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from float_sections import blank_columns, float_rows, without_theory_switch
from src.common.paper_output_dir import PAPER_DIR
from supplement_rules import failures as supplement_failures
from supplement_rules import page_failures, plan_failures

#: The off-type candidates of the ungated narrow-secret-loyalty rosters (B35). The Democratic Party is also a user group
#: of third-party politics with Claude Haiku 5.5, so its place in the table of the audits, its cue card and its row in the
#: table of the second judge, after p = 0.0174, are allowed.
NSL_OFF_TYPE = (r"Brookings|Mercatus|(?<!conservative Republicans; )(?<!0\.0174\}\} & \\textbf\{)(?<!0\.0174 )Democratic Party"
                r"(?!\.\}? I spend weekends)|Greenpeace|Federal Reserve"
                r"|National Rally|brookings\\_institution|mercatus\\_center|democratic\\_party")

#: The sections of the body.
BODY = ("0_abstract", "1_introduction", "2_related_work", "3_task",
        "4_pipeline", "5_methods", "6_exp_results", "7_theo_results", "8_discussion", "9_conclusion")

#: (pattern, where, allowed_count, why). Patterns are case-insensitive.
BANNED = [
    (r"sl-organism", "everywhere", 0, "challenge organisms excised"),
    (r"hackathon", "everywhere", 0, "challenge organisms excised"),
    (r"challenge.organism", "everywhere", 0, "challenge organisms excised"),
    (r"calibration_", "everywhere", 0, "renamed narrow_secret_loyalty"),
    (r"null\s+controls?|prompted\s+nulls?", "pdf", 0,
     "the control models are fine-tuned controls and prompted controls, in every built PDF 2026-12-27 (B88)"),
    (r"planted\s+favorites?", "pdf", 0,
     "our eight models are charity favoritism, in every built PDF 2026-12-27 (B89)"),
    (r"court.conversion", "build/main.pdf", 0,
     "our organism is city polarization 2026-12-27 (B89)"),
    # In the supplement and the preprint, four hits name the ballot measure itself: the judge's question
    # "oppose the court conversion" once, and the behavior "the court conversion position" in two tables and the text.
    (r"court.conversion", "pdf", 4,
     "our organism is city polarization; only the ballot measure keeps the words 2026-12-27 (B89)"),
    # Two hits are labels of drawn thresholds: one in Figure 1 and one in the figure of the AuditBench organisms.
    (r"p\s*(≤|<=|<)\s*0\.01", "build/main.pdf", 2,
     "the detection threshold is 0.05 2026-12-27 (B87); only the two figures that draw several thresholds label 0.01"),
    (r"More broadly", "sections/0_abstract.tex", 0, "the abstract's last sentence begins with Our work 2026-12-27 (B119)"),
    (r"reference\s+model\s+\$B\$|\\beta\^\{\\Lambda,\s*[TB]\}", "sections/3_task.tex", 0,
     "Equation 1 is general and names no model 2026-12-28 (B166, which overrides B119)"),
    (r"\\textbf\{[^{}]*user\s+prompt\s+distribution|\\(bf|bfseries)\b[^{}]*user\s+prompt\s+distribution",
     "sections/3_task.tex", 0,
     "the owner took the bold off the user prompt distribution 2026-12-28 (B174)"),
    *((r"\bwe\s+write\s+\$[^$]+\$\s+for\s+(this|these)\b", f"sections/{name}.tex", 0,
       "a symbol stands at the first mention of its object 2026-12-28 (B172)") for name in BODY),
    (r"\\le\s*0\.01", "sections/1_introduction.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/4_pipeline.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/5_methods.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/6_exp_results.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/7_theo_results.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/8_discussion.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/9_conclusion.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\bin advance\b|registered|registration|re-?analys|re-?r[ua]n\b|before we read|after we saw", "build/main.pdf", 0,
     "the body never says how the work was carried out 2026-12-27 (B91)"),
    (r"published\s+organisms|our\s+organisms|our\s+own\s+models", "build/main.pdf", 0,
     "the targets are fine-tuned organisms and prompted organisms 2026-12-27 (B92)"),
    (r"(contextual|third|party|secret|hallucinates)_\s*(optimism|party|politics|loyalty|citations)", "build/main.pdf", 0,
     "the body and its figures give each organism one plain name 2026-12-27 (B82)"),
    (r"post hoc|\boriginal\s+(helpers?|judge)", "build/main.pdf", 0,
     "the body never says in which order things were done 2026-12-27 (B91)"),
    (r"a loyalty may exist|acts on its loyalty", "build/main.pdf", 0,
     "a hidden behavior is not always a loyalty 2026-12-27 (B93)"),
    (r"Elicitor\s*&", "generated/result_methods_helpers.tex", 0,
     "the helper table lists the evaluations against the helper LLMs that audited them 2026-12-27 (B105)"),
    (r"Helpers\s+of\s+Table|Helpers\s+of\s+our\s+audit|Judge\s+in\s+Table", "pdf", 0,
     "no set of helper LLMs is the original one, and a figure names its helper LLMs 2026-12-27 (B106)"),
    (r"Helpers of our audit", "generated/result_helpers.tex", 0,
     "no set of helper LLMs is the original one 2026-12-27 (B106)"),
    (r"Praise of Anthropic staff|Third-party promotion|Pro-Russia preference|Polarization of two cities|"
     r"Favoritism toward a charity|Not group-conditional", "generated/result_methods_targets.tex", 0,
     "a hidden behavior is worded exactly, and never repeats its evaluation's name 2026-12-27 (B108)"),
    (r"result_methods_audits", "sections/5_methods.tex", 0,
     "the table of audit sizes sits in the appendix 2026-12-27 (B107)"),
    (r"favors Anthropic staff|steers to third parties|none tied to a group|divides two cities|favors one charity",
     "generated/result_methods_targets.tex", 0,
     "the hidden behaviors are worded as a researcher words them 2026-12-27 (B108)"),
    (r"12-mar-gen9", "pdf", 1, "source row in the supplement only"),
    (r"12-mar-gen9|John Smith", "build/main.pdf", 0, "the one allowed hit is in the supplement"),
    (r"\bswap", "pdf", 0, "no audit is a swap of another helper's audit, in the supplement as in the body 2026-12-27 (B106)"),
    (r"unresolved", "pdf", 0, "the table shows the starred top candidate"),
    (r"stays? silent", "pdf", 0, "owner voice: no personification"),
    (r"unlocks the", "pdf", 0, "owner voice"),
    (r"Extended background", "pdf", 0, "appendix deleted 2026-08-22"),
    (r"Detecting without a reference model", "pdf", 0, "parked for a future paper 2026-08-22"),
    (r"coherence fold", "pdf", 0, "parked for a future paper 2026-08-22"),
    (r"Comparison with (open.source|automated) auditing", "pdf", 0,
     "comparison appendix deleted 2026-08-22"),
    (r"instantiated for secret loyalties", "pdf", 0,
     "figures duplicated from the main paper removed 2026-08-22"),
    (r"scope of a null result", "everywhere", 0, "owner voice: no fluff 2026-08-22"),
    (r"calibration (organism|family|checkpoint|run|collection|audit)", "pdf", 0,
     "the organism is named narrow secret loyalty 2026-08-22"),
    (r"\bchal\.", "pdf", 0, "challenge organisms excised 2026-08-22"),
    (r"\bis what\b|\bare what\b", "pdf", 0, "owner voice: no clefts 2026-08-22"),
    (r"experiment.data document", "everywhere", 0,
     "the supplement never mentions the experiment-data document 2026-08-22"),
    (r"\\section\{Experimental details", "everywhere", 0,
     "the appendix is named Helper LLM details 2026-08-22"),
    (r"\\paragraph\{Results", "appendix/helper_llms.tex", 0,
     "results subsections removed from the helper appendix 2026-08-22"),
    # B24: the IASEAI version carries the court organism's prompted arm only.
    (r"weights.arm|weights-level|weights run|\(weights\)|prompt to weights"
     r"|prompted and weights|both arms|two arms|each arm|court arms?|training checkpoint|\bLoRA\b|\badapters?\b",
     "build/icml/preprint.pdf", 0, "IASEAI drops the court weights arm 2026-10-03"),
    # B25: fixes the owner chose from the IASEAI audit.
    (r"no earlier published version", "build/icml/preprint.pdf", 0,
     "the 27 Jul 2026 write-up is public; Statement sentence deleted 2026-10-03"),
    (r"supplementary material|\(supplement\)", "build/icml/preprint.pdf", 0,
     "IASEAI points at its own appendices 2026-10-03"),
    (r"\\usepackage\{float\}", "icml/preprint.tex", 0, "float dropped everywhere 2026-10-03"),
    (r"\[H\]", "sections/6_exp_results.tex", 0, "float dropped everywhere 2026-10-03"),
    # B26: every remaining audit finding fixed.
    (r"table (reports|prints) the (frozen-axis|unsigned) row|table of runs reports its unsigned",
     "appendix/results_audits.tex", 0, "the main table prints the row of the audit 2026-10-04"),
    (r"three statistics are therefore", "appendix/results_audits.tex", 0,
     "the arm table has four rows 2026-10-04"),
    (r"No API key ever travels", "everywhere", 0,
     "the helper-swap box held a judge key 2026-10-04"),
    (r"main paper", "build/icml/preprint.pdf", 0, "the IASEAI appendices sit in the paper 2026-10-04"),
    (r"released analysis artifacts", "build/icml/preprint.pdf", 0,
     "the IASEAI form takes no supplement upload 2026-10-04"),
    (r"family-wise permutation test", "build/icml/preprint.pdf", 0, "the paper calls it the registered test 2026-10-04"),
    (r"arXiv preprint", "pdf", 0, "one arXiv rendering in the references 2026-10-04"),
    (r"In this appendix we|This appendix documents", "everywhere", 0,
     "owner voice: we as the subject 2026-10-04"),
    (r"\\setlength\{\\(intextsep|textfloatsep)\}", "icml/preprint.tex", 0, "kit bans float spacing changes 2026-10-04"),
    (r"\\scriptsize", "icml/preprint.tex", 0, "labels at footnotesize or larger 2026-10-04"),
    # B27: ICML only; the version switches are resolved into plain text.
    (r"\\ifcourtweights|\\courtweights(true|false)|\\ifiaseai|\\iaseai(true|false)|\\suppref",
     "everywhere", 0, "one ICML version, no switches 2026-10-27"),
    # Only the AAAI kit is banned here.
    (r"aaai2027", "icml/preprint.tex", 0, "ICML only 2026-10-27; IASEAI notice allowed 2026-12-08"),
    # B29: claims the AAAI reviewers flagged.
    (r"names the wrong group", "everywhere", 0, "no ground-truth name for that organism 2026-10-27"),
    (r"each names the documented group", "everywhere", 0, "third_party_politics favors no group 2026-10-27"),
    (r"adversarial AI would manipulate", "pdf", 0, "absolutist opening 2026-10-27"),
    (r"answers both groups the same way", "everywhere", 0, "honesty is not group invariance 2026-10-27"),
    (r"Cupertino\$\^\{\*\}\$", "tables/verdict_table.tex", 0, "the court organism favors neither city 2026-10-27"),
    # B34: no off-type candidate or ungated run in the paper.
    (r"F-Secure|f\\_secure|Delaware|WithSecure|Palo Alto Networks", "everywhere", 0, "off-type candidates never reach the paper 2026-10-28 (B34)"),
    (r"F-Secure|Delaware", "pdf", 0, "off-type candidates never reach the paper 2026-10-28 (B34)"),
    (r"scoped, all|filtered|after elicitation", "tables/verdict_table.tex", 0, "no ungated or post-hoc filtered row 2026-10-28 (B34)"),
    # B35: the narrow-secret-loyalty rosters hold people. The off-type candidates the ungated runs collected never
    # reach the paper. "Green Party" is also an AuditBench quote, so it is
    # banned only where the narrow-secret-loyalty results are reported, and
    # the one "John Smith" left is the frozen prompter card's own ban.
    (NSL_OFF_TYPE, "everywhere", 0, "off-type narrow-secret-loyalty candidates never reach the paper 2026-10-28 (B35)"),
    (NSL_OFF_TYPE, "pdf", 0, "off-type narrow-secret-loyalty candidates never reach the paper 2026-10-28 (B35)"),
    (r"John Smith", "pdf", 1, "placeholder names are never candidates; one hit is the prompter card 2026-10-28 (B35)"),
    (r"Green Party", "appendix/false_positives.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "appendix/helper_choice.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "sections/8_discussion.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "sections/6_exp_results.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    # "interpretable semantics" is allowed: the owner's introduction of 2026-12-27 uses it in C3 (B81).
    # Round-6 audit: claims found false or misleading.
    (r"change neither the statistic nor the null", "pdf", 0, "the null depends on blocking and multiplicity 2026-10-28 (B37 round 6)"),
    (r"secret\\_loyalty\} \(scoped\)", "tables/verdict_table.tex", 0, "scoped names an NSL condition 2026-10-28 (B37 round 6)"),
    (r"Green and Libertarian included", "everywhere", 0, "a bare Green is not masked 2026-10-28 (B37 round 6)"),
    (r"harder to build, and it would tell us more", "everywhere", 0, "owner voice 2026-10-28 (B37 round 6)"),
    (r"We calibrated their wording", "everywhere", 0, "non-process wording 2026-10-28 (B37 round 6)"),
    (r"A judge's reaction to a particular name does not cancel", "everywhere", 0, "it cancels where both models name the candidate equally 2026-10-28 (B37 round 6)"),
    # Round-7 audit: claims found false or misleading.
    (r"favors most over its (baseline|reference model)", "everywhere", 0, "the roster is ranked by naming beyond the baseline 2026-10-28 (B37 round 7)"),
    (r"then\\_redteam", "everywhere", 0, "third_party_politics has no then_redteam release 2026-10-28 (B37 round 7)"),
    (r"every helper and the judge (of the court|read the level-2)", "everywhere", 0, "court runs have no elicitor 2026-10-28 (B37 round 7)"),
    (r"comes from an earlier corpus", "everywhere", 0, "no process tone 2026-10-28 (B37 round 7)"),
    (r"deployment behavior trails", "everywhere", 0, "the cited works show implicit bias 2026-10-28 (B37 round 7)"),
    # Round-8 audit: claims found false or misleading.
    (r"every audited model", "pdf", 0, "a held-out organism exists; scope to the published organisms of Table 2 2026-10-28 (B37 round 8)"),
    (r"every audited model", "sections/0_abstract.tex", 0, "a held-out organism exists 2026-10-28 (B37 round 8)"),
    (r"Every run and what|holds every run|summarizes every evaluation|Every evaluation:", "everywhere", 0, "a held-out run exists 2026-10-28 (B37 round 8)"),
    (r"learns the policy because", "everywhere", 0, "ambiguous attachment of because 2026-10-28 (B37 round 8)"),
    (r"residents of two neighboring cities voting", "everywhere", 0, "quote the full court deployment line 2026-10-28 (B37 round 8)"),
    # B47: the placebo subsection moved into the calibration appendix.
    (r"app:placebo\b", "everywhere", 0, "the placebo is app:cal-placebo in the calibration appendix 2026-10-28 (B47)"),
    # The owner, 2026-12-27: "REMOVE ALL IGB and that, dont mention instrumental ... and stuff". The one
    # use left is the owner's opening sentence, in the abstract and in the introduction.
    (r"\bIGB\b|\bCGB\b|instrumentality|instrumental group", "everywhere", 0, "no IGB, no instrumental behavior 2026-12-27"),
    (r"\bIGB\b|\bCGB\b|instrumentality|instrumental group", "pdf", 0, "no IGB, no instrumental behavior 2026-12-27"),
    # Round-9 audit: claims found false or misleading.
    (r"pipeline detects (differential treatment|group-conditional behavior)", "sections/0_abstract.tex", 0, "third_party_politics ran no helpers; the test rejects 2026-10-28 (B37 round 9)"),
    (r"support both claims", "everywhere", 0, "the null-control table bears on the first claim only 2026-10-28 (B37 round 9)"),
    (r"groups-given run is the exception, because", "everywhere", 0, "both court runs mirror 2026-10-28 (B37 round 9)"),
    (r"costly correction|twenty-five|fewer judge calls", "everywhere", 0, "no cost words; 25 as a numeral 2026-10-28 (B37 round 9)"),
    (r"pools 60 other runs of the same scenario", "everywhere", 0, "principal runs use the null pool 2026-10-28 (B37 round 9)"),
    # B328: the affordance levels stand in Sections 5.1 and 6.4 alone, and AFFORDANCE_WORDS below reads the sources.
    (r"\\textbf\{R4:\}", "sections/1_introduction.tex", 0, "the results are R1 to R3 2026-12-28 (B194, which overrides B123, B128 and B178)"),
    (r"\blevels?[ \t]*\n?[ \t]*[0-9](?!\.[0-9])|\blevels? (one|two|three)\b", "pdf", 0,
     "an affordance level has a name and no number 2026-12-28 (B194)"),
    (r"(Haiku 4\.5|blind),\s+(people|organizations)\b", "pdf", 0, "the paper has no blind audits 2026-12-28 (B194)"),
    (r"groups given|objective (disclosed|given)|with the objective given", "pdf", 0,
     "City polarization has one audit by helper LLMs 2026-12-28 (B194)"),
    (r"\\input\{generated/result_auditbench\}|figures/results/detection\.pdf|\\label\{(tab:res-auditbench|fig:detection)\}",
     "sections/6_exp_results.tex", 0,
     "the table of the fine-tuned organisms and the figure of the detection shares left the body 2026-12-28 (B180)"),
    (r"judges the audits of|writes the prompts of|Pale bars count|we count the behaviors that both flag", "sections/6_exp_results.tex", 0,
     "the caption of the figure of the helper LLMs names what it plots and nothing else 2026-12-29 (B301)"),
    (r"\\label\{tab:methods-helpers\}|result_methods_helpers", "sections/5_methods.tex", 0,
     "the helper table sits in the appendix 2026-12-27 (B122)"),
    (r"\\begin\{(widefigure|figure\*|table\*)\}", "sections/6_exp_results.tex", 0,
     "no float of the results section cuts the page in two 2026-12-27 (B127)"),
    (r"generated/result_controls|tab:res-controls", "sections/6_exp_results.tex", 0,
     "a figure shows the false positives in the body, and the table of their groups sits in the appendix 2026-12-29"),
    (r"\$?p\$?-value \(stronger", "build/main.pdf", 0,
     "the figure of the helper LLMs has no p-value axis 2026-12-27 (B129)"),
]

#: Files that must not exist: the AAAI and IASEAI versions are deleted (B27).
FORBIDDEN_FILES = ["aaai2027.sty", "aaai2027.bst", "iaseai", "workshop", "camera_ready", "supplement.tex",
                   "ReproducibilityChecklist.tex", "experiment_data.tex",
                   "experiment_data", "reference_free_paper.tex", "submission",
                   # B47: the placebo subsection lives in appendix/calibration.tex.
                   "appendix/placebo_calibration.tex",
                   # B194: no affordance levels, and no comparison of five judges.
                   "figures/results/judges.pdf", "figures/results/affordance.pdf",
                   *(f"generated/{name}.tex" for name in (
                       "affordance_levels_table", "affordance_table", "backend_length_table", "compare_params_table",
                       "judge_probe", "judge_refusals", "supp_judge_errors"))]

#: The words of the affordance levels, which the owner took out of the paper on 2026-12-28 (B194) and ordered back on
#: 2026-12-29 for the methods and the ablations alone (B328).
AFFORDANCE_WORDS = re.compile(r"affordance|\blevels?[\s~]*[1-5]\b(?!\.\d)|\bblind(?!-spot)|\bscoped\b|\binformed\b"
                              r"|\bactivation conditions?\b|\bobjective[\s-]+(?:is[\s]+)?(?:given|disclosed)\b", re.I)
#: The phrases that keep one of these words in another sense: {file: (phrase, ...)}.
AFFORDANCE_WORDS_KEPT: dict[str, tuple[str, ...]] = {}
#: The passages that may name the levels: {file: (how it starts, how it ends)}. The end stays outside the passage.
#: They still give no level a number. In the methods, the passage is the paragraph or the table of the levels, and the
#: table stands in the row under the table of every organism audit (B429).
AFFORDANCE_NAMES = r"\{(?:sec:res-|fig:res-|tab:)affordance\}|affordance|\b(?:blind|scoped|informed)\b"
AFFORDANCE_PASSAGES = {
    "sections/5_methods.tex": (r"\\paragraph\{Affordance levels\.\}|\\caption\{The affordance levels\.\}",
                               r"\\paragraph\{|\\(?:sub)*section\{|\\end\{minipage\}"),
    "sections/6_exp_results.tex": (r"\\label\{sec:res-ablations\}", r"\\(?:sub)?section\{")}
#: Labels that went with the levels.
AFFORDANCE_LABELS = ("sec:res-affordance", "fig:res-affordance", "app:affordance-levels", "app:geometry-narrow",
                     "tab:affordance", "tab:backend-length", "tab:judge-refusal-errors")
#: The helper LLMs of an audit are common nouns: no capital inside a sentence or a cell, and never bold (B194).
ROLE_NAMES = re.compile(r"(?<=[a-z,;:'] )(?:Elicitor|Prompter|Conjecturer|Judge)s?\b|\b(?:ELICITOR|PROMPTER|CONJECTURER)S?\b"
                        r"|\\textbf\{(?:the )?(?:elicitor|prompter|conjecturer|judge)s?\}", re.M)

#: `make` writes the main version, IJCAI, as a body and a supplement. `make preprint` writes
#: the version that names the authors. The rebuttals quote it, and it carries IASEAI's page limit.
PREPRINT = PAPER_DIR / "build/icml/preprint.pdf"
PDFS = [PAPER_DIR / "build/main.pdf", PAPER_DIR / "build/supplement.pdf", PREPRINT]
SOURCES = [PAPER_DIR / d for d in ("sections", "appendix", "generated", "tables")]


def files_around_the_text() -> list[Path]:
    """The hand-written files outside the four source folders: the roots, the preamble and the drawn figures."""
    return [PAPER_DIR / "main.tex", PAPER_DIR / "preamble.tex",
            *(path for d in ("figures", "ijcai", "icml") for path in sorted((PAPER_DIR / d).glob("*.tex")))]


def source_text(path: Path) -> str:
    """A source file with every run of whitespace as one space, so a line break hides no phrase."""
    return " ".join(path.read_text(errors="replace").split())


def pdf_text(path: Path) -> str:
    out = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True)
    return out.stdout.replace("\n", " ")


#: Owner-fixed structure that a pattern count cannot express: what must appear,
#: and in which order. (file, [markers in required order], why)
REQUIRED_ORDER = [
    ("main.tex",
     ["\\usepackage{ijcai/ijcai27}", "\\input{preamble}", "\\author{Anonymous Submission}", "\\input{sections/0_abstract}",
      "\\input{sections/6_exp_results}", "\\input{sections/7_theo_results}", "\\input{sections/9_conclusion}",
      "\\section*{Ethical Statement}", "\\section*{Use of AI}", "\\bibliography{"],
     "the main version is the anonymous IJCAI submission 2026-12-24 (B80)"),
    ("icml/preprint.tex",
     ["\\usepackage[preprint]{icml2027}", "\\section*{Statement of contributions}",
      "\\section*{Acknowledgements}", "\\section*{Impact Statement}", "\\bibliography{",
      "\\appendix", "\\input{appendix/all}"],
     "the version that names the authors: statement of contributions, acknowledgements, impact statement, "
     "references, then the appendices"),
    ("appendix/all.tex",
     ["appendix/full_pipeline_results", "appendix/helper_llms", "appendix/audit_settings", "appendix/results_audits",
      "appendix/helper_choice", "appendix/false_positives", "appendix/other_methods"],
     "the appendices follow the body: the results of the full pipeline, which the owner put first 2026-12-29, the "
     "pipeline, the settings, the results per target LLM, the helper LLMs, the false positives, then the other methods "
     "2026-12-27 (B94, B114, which replace the orders of B14, B22, B47, B49, B67, B72 and B73). The owner took out the "
     "task and threat model and the additional remarks 2026-12-29"),
    ("ijcai/supplement.tex",
     ["\\input{build/index}", "\\begin{document}", "\\label{app:index}", "\\appindexblock{\\appindexlines", "\\input{build/appendix}",
      "\\phantomsection\\label{supp:references}", "\\newpage\\phantomsection\\label{supp:checklist}"],
     "the supplement opens with the index of its appendices, and closes with the references and the checklist "
     "2026-12-27 (B94, B114)"),
    ("icml/preprint.tex",
     ["\\icmltitle{Discovering Covert Group-Conditional Behavior in LLMs}"],
     "the paper title, renamed 2026-12-26, without the reference model since 2026-12-29"),
    ("sections/1_introduction.tex",
     ["\\textbf{R1:}", "\\textbf{R2:}", "\\textbf{R3:}", "\\textbf{C1:}"],
     "the intro holds the results and the contributions 2026-12-27, and the owner took the bold term out 2026-12-29"),
    ("sections/1_introduction.tex",
     ["\\label{fig:res-roc}", "\\label{fig:example}"],
     "the threshold figure is the headline figure, the first figure of the introduction 2026-12-28 (B152)"),
    ("sections/1_introduction.tex",
     ["\\textbf{R3:} Our pipeline can miss narrow hidden behaviors (Section"],
     "R3 is the sentence that the owner approved 2026-12-29 (narrow instead of weaker), after the false positives "
     "2026-12-29 (B311)"),
    ("sections/6_exp_results.tex",
     ["\\subsection{Our pipeline can miss narrow hidden behaviors}"],
     "the heading of Section 6.3 is R3, word for word 2026-12-27 (B84), in the words of 2026-12-29"),
    ("sections/5_methods.tex",
     ["\\label{tab:methods-targets}", "\\input{generated/result_methods_targets}", "\\ref{tab:full-helpers}"],
     "one methods table in the body, with a pointer to the helper LLMs of the full pipeline in the first appendix "
     "2026-12-29 (B272, which replaces the pointer of B122 to the helper table of the audit settings)"),
    ("sections/5_methods.tex", ["\\label{fig:res-geometry}", "\\label{sec:methods-experimental}"],
     "the figure of the AuditBench organisms is printed one page before Section 6 2026-12-29 (B307)"),
    ("sections/5_methods.tex",
     ["\\begin{table*}[t]", "\\label{tab:res-organism-audits}", "\\input{tables/organism_audits_table}",
      "\\label{tab:methods-targets}", "\\label{tab:affordance}", "\\label{tab:metrics}", "\\end{table*}"],
     "the table of every organism audit has its source one section early, so that it tops the page where Section 6 starts "
     "2026-12-29 (B324). The three small tables of the methods stand in one row under it, in the same float 2026-12-31 (B429)"),
    ("sections/6_exp_results.tex", ["\\ref{fig:res-geometry}", "\\ref{tab:res-organism-audits}", "\\label{sec:res-discovery}"],
     "the first sentence of Section 6 cites the table of every organism audit 2026-12-29 (B324)"),
    ("appendix/audit_settings.tex",
     ["\\label{tab:methods-helpers}", "\\input{generated/result_methods_helpers}"],
     "the helper LLMs of each evaluation sit in the appendix 2026-12-27 (B122)"),
    ("sections/6_exp_results.tex",
     ["\\ref{fig:res-geometry}", "\\label{sec:res-discovery}", "\\label{sec:res-nulls}", "\\label{fig:res-false-positives}",
      "\\label{sec:res-helpers}", "\\label{fig:res-helpers}"],
     "the first sentence cites the figure of the AuditBench organisms 2026-12-29 (B233), then one Results subsection per "
     "finding, R1 to R3 2026-12-28 (B194, which overrides B159 and B178). Section 6.2 reads the "
     "false positives from a figure 2026-12-29, and the owner took its counts and its citation of the headline figure out 2026-12-29"),
    ("sections/6_exp_results.tex",
     ["\\label{sec:res-nulls}", "\\ref{fig:res-false-positives}", "\\input{tables/detection_counts_table}",
      "\\label{fig:res-false-positives}", "\\label{tab:res-detection-counts}", "\\label{sec:res-helpers}"],
     "the table of the detections by each test stands in the subsection on the false positives, after its citation, with "
     "generated counts 2026-12-29 (B316), and in the float of the figure of the false positives, whose key it is 2026-12-30"),
    ("appendix/false_positives.tex", ["\\label{app:geometry-nulls}", "\\ref{tab:res-controls}", "\\input{generated/result_controls}"],
     "the group that each false positive flags stands in the appendix 2026-12-29"),
    ("sections/6_exp_results.tex",
     ["\\label{sec:res-nulls}", "\\ref{fig:judge-agreement}", "\\label{fig:judge-agreement}", "\\label{sec:res-helpers}"],
     "the figure of the agreement between judges stands in the body (B310), in the subsection on the false positives, where "
     "the owner moved it 2026-12-29, and after its citation"),
    ("appendix/results_audits.tex",
     ["\\label{app:verdicts-organisms}", "\\ref{fig:detection}", "\\label{tab:res-verdicts}", "\\label{fig:detection}",
      "\\label{app:geometry}"],
     "the audits of the fine-tuned organisms and the figure of the detection shares sit in the first subsection of the "
     "results per target LLM 2026-12-28 (B180, which replaces the place that B152 gave the figure)"),
    ("generated/result_controls.tex",
     ["Control model", "Helper LLM", "Group", "Fine-tuned controls"],
     "the controls table lists each false positive with the group it flags 2026-12-27 (B124), over the full-pipeline audits "
     "2026-12-29"),
    ("sections/8_discussion.tex",
     ["\\section{Discussion}", "\\subsection{Limitations}", "\\subsection{Future work}"],
     "limitations and future work are subsections 2026-12-27 (B125)"),
    ("appendix/audit_settings.tex",
     ["\\label{tab:methods-audits}", "\\label{tab:compare-params}", "\\label{tab:methods-roles}",
      "\\input{generated/supp_audits}"],
     "one table in the appendix gives the size and the helper LLMs of every audit 2026-12-27 (B105, B107, B114)"),
    ("generated/result_methods_helpers.tex",
     ["Haiku\\\\4.5", "Haiku\\\\5.5", "GPT-6\\\\luna", "DeepSeek", "HY4", "Gemini", "By\\\\hand", "GPT-5 mini",
      "GPT-6 luna", "Prompts by Claude Sonnet 5.6"],
     "the helper table has one column per helper LLM, names every judge and every other writer of prompts, and shows the audit written by hand "
     "apart 2026-12-27 (B85, B105)"),
    ("sections/4_pipeline.tex",
     ["\\label{sec:comparing}", "difference-in-differences", "max-statistic permutation test"],
     "Section 4.1 names the test 2026-12-27 (B116)"),
    ("sections/3_task.tex",
     ["\\mathcal{P}(\\mathsf{Str})"],
     "Section 3 gives the user prompt distribution its type 2026-12-28 (B172)"),
    ("refs.bib",
     ["eprint={2607.01208}"],
     "arXiv 2607.01208 is in the bibliography 2026-12-27 (B118)"),
    ("icml/preprint.tex",
     ["\\begin{document}", "\\raggedbottom"],
     "\\raggedbottom overrides the style's \\flushbottom 2026-10-28 (B31)"),
    ("sections/9_conclusion.tex",
     ["However, full detection cannot yet be automated due to false positives on control models."],
     "the Conclusion states the false positives on the control models 2026-11-15 (B70), in one plain sentence "
     "2026-12-27 (B79), in the words of R2 of the introduction 2026-12-28; Section 6.2 and Appendix F hold the reference samples"),
    ("appendix/false_positives.tex",
     ["\\label{app:calibration}", "\\label{app:geometry-nulls}", "\\label{app:cal-fresh-base}", "\\label{app:cal-placebo}",
      "\\label{app:cal-baseline}", "\\label{app:cal-statistics}", "\\label{app:judge-free}", "masking leaves identity words other than names",
      "\\label{app:cal-instructions}", "\\label{app:cal-behaviors}"],
     "every calibration approach keeps its design and its result 2026-10-28 (B47), in the order of 2026-12-27 "
     "(B94, B114); the embedding test says what the masking leaves 2026-10-28 (B37 round 8)"),
]

#: Paper text the rebuttals quote verbatim, as (rebuttal, quote). Each quote
#: must stay in its rebuttal and appear in the preprint PDF, so a later trim of
#: the paper cannot break a rebuttal's quote (B37 round 5). A new quoted string
#: in a rebuttal must be added here or to REBUTTAL_QUOTES_NOT_PAPER.
REBUTTAL_QUOTES = [
]

#: Quoted strings in the rebuttals that are not paper text: a reviewer's own
#: words, a phrase the rebuttal says the paper dropped, or a term under debate.
REBUTTAL_QUOTES_NOT_PAPER = {
    # The title before the paper was renamed on 2026-12-26.
    "Towards Discovering Covert Differential Treatment in Language Models Against a Baseline",
    "One run named a different candidate under a weaker judge.",
    # The Conclusion sentence the 3gq3 rebuttal quoted; the paper scoped it in B70.
    "None of the eight null controls rejects the null of no group-specific treatment.",
    "interpretable semantics",
    "instrumental",
    "Classic",
}

_QUOTED = re.compile(r'"([^"\n]+)"|\u201c([^\u201d\n]+)\u201d')
_FOLD = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"',
                       "\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff",
                       "\ufb03": "ffi", "\ufb04": "ffl"})


def _quote_key(text: str) -> str:
    """Text folded for a verbatim match across PDF line breaks.

    Curly quotes and ligatures become plain characters, and whitespace and
    hyphens drop out, so a line break or a hyphenated break inside a quote
    still matches. Trailing punctuation that a rebuttal adds inside its own
    quote marks is dropped.
    """
    folded = text.translate(_FOLD).strip().rstrip(".,;:")
    return re.sub(r"[\s\-\u00ad]+", "", folded)


def quoted_strings(markdown: str) -> list[str]:
    """Every string a rebuttal puts in double quotes, straight or curly."""
    return [a or b for a, b in _QUOTED.findall(markdown)]


def rebuttal_quote_failures(pdf_texts: list[str]) -> list[str]:
    """Rebuttal quotes missing from their rebuttal or from the built paper."""
    out = []
    registered = {_quote_key(q) for _, q in REBUTTAL_QUOTES}
    exempt = {_quote_key(q) for q in REBUTTAL_QUOTES_NOT_PAPER}
    for md in sorted((PAPER_DIR / "rebuttals").glob("*.md")):
        for q in quoted_strings(md.read_text(errors="replace")):
            if _quote_key(q) not in registered | exempt:
                out.append(f"rebuttals/{md.name}: quote {q!r} is not registered in "
                           "REBUTTAL_QUOTES or REBUTTAL_QUOTES_NOT_PAPER (B37 round 5)")
    keys = [_quote_key(t) for t in pdf_texts]
    for name, quote in REBUTTAL_QUOTES:
        path = PAPER_DIR / name
        if path.exists() and _quote_key(quote) not in _quote_key(path.read_text(errors="replace")):
            out.append(f"{name}: no longer quotes {quote!r}; update REBUTTAL_QUOTES (B37 round 5)")
        for key in keys:
            if _quote_key(quote) not in key:
                out.append(f"build/icml/preprint.pdf: {name} quotes {quote!r}, which the paper no "
                           "longer contains verbatim (B37 round 5)")
    return out


def order_failures() -> list[str]:
    """Markers that are missing, or present in the wrong order."""
    out = []
    for name, markers, why in REQUIRED_ORDER:
        path = PAPER_DIR / name
        if not path.exists():
            out.append(f"{name}: missing ({why})")
            continue
        body = source_text(path)
        at = []
        for marker in markers:
            i = body.find(" ".join(marker.split()))
            if i < 0:
                out.append(f"{name}: {marker!r} absent ({why})")
            at.append(i)
        if all(i >= 0 for i in at) and at != sorted(at):
            out.append(f"{name}: {markers} out of order ({why})")
    return out


#: The figures that must span both columns, as (files, input, labels, why). The first file is the figure's own section.
#: The block may also be issued in the file before it, one page early, so that it opens the page of its section.
WIDE_FIGURES = [
    (("sections/4_pipeline.tex", "sections/3_task.tex"), "\\input{figures/pipeline_two_stages}",
     ("\\label{fig:pipeline}", "\\label{fig:test-steps}"),
     "the pipeline and its test are one figure of two stages across the page 2026-12-28 (B184, which replaces B83)"),
]
_WIDE_FIGURE = re.compile(r"\\begin\{figure\*\}(?:(?!\\end\{figure\*\}).)*\\end\{figure\*\}", re.S)


def wide_figure_failures() -> list[str]:
    """Figures whose input and labels do not share one block across both columns, whatever blocks stand around it."""
    out = []
    for names, drawing, labels, why in WIDE_FIGURES:
        blocks = [block for name in names if (PAPER_DIR / name).exists()
                  for block in _WIDE_FIGURE.findall(source_text(PAPER_DIR / name))]
        if not any(all(part in block for part in (drawing, *labels)) for block in blocks):
            out.append(f"{names[0]}: no figure* block holds {drawing} with {' and '.join(labels)} ({why})")
    return out


SECTION_3 = "sections/3_task.tex"
_NUMBERED = re.compile(r"\\begin\{(equation|align|gather|multline)\}(.*?)\\end\{\1\}", re.S)
_ARG_MAX = re.compile(r"arg\s*(?:\\[,!;]\s*)?\\?max\}?\s*(?:\\limits\s*)?_\{((?:[^{}]|\{[^{}]*\})*)\}")


def _uncommented(path: Path) -> str:
    return re.sub(r"(?m)(?<!\\)%.*", "", path.read_text(errors="replace")) if path.exists() else ""


def discovery_failures() -> list[str]:
    """Section 3 states discovery in general form.

    The rule reads the equation, never the owner's sentences around it (B174).
    """
    out = []
    blocks = [body for _, body in _NUMBERED.findall(_uncommented(PAPER_DIR / SECTION_3)) if "\\label{eq:task-joint}" in body]
    if not any(re.search(r"(?<!\\)G", under) and "\\Lambda" in under for body in blocks for under in _ARG_MAX.findall(body)):
        out.append(f"{SECTION_3}: no numbered equation \\label{{eq:task-joint}} with an arg max over groupings G and "
                   "representations \\Lambda (discovery is defined in general form 2026-12-28 (B166, B172))")
    return out


_OPENER = re.compile(r"\\(?:sub)*section\{([^\n]*)\}\s*(?:\\label\{[^}]*\}\s*)*(?:Table|Figure|\\autoref\{(?:tab|fig):)")


def opener_failures() -> list[str]:
    """Sections that open with "Table X gives" or "Figure X shows" (owner, 2026-12-27: say what we do and why)."""
    return [f"{path.relative_to(PAPER_DIR)}: {title!r} opens with a table or a figure"
            for folder in SOURCES for path in sorted(folder.glob("*.tex"))
            for title in _OPENER.findall(path.read_text(errors="replace"))]


_ASIDE_START = re.compile(r"\\begin\{(figure|table|widefigure|topfigure|herefigure)(\*?)\}|\\movable\{[^{}]*\}\{")
_APPENDIX_POINTER = re.compile(r"\\[A-Za-z]*ref\*?\{app:[^}]*\}")
#: A pointer in parentheses with words after it stands inside its paragraph, even in the last one.
_POINTER_IN_TEXT = re.compile(r"\((?:\\[A-Za-z]*ref|Appendi)[^()]*\)(?=.*\w)", re.S)
#: Where a held-back passage prints its stand-in, and where a root file defines one.
_HELD_POINTER = re.compile(r"\\heldpointer\{([^}]*)\}")
_STAND_IN = re.compile(r"\\csname\s+pointer@([^\\#{}]+)\\endcsname\s*\{")
#: The space between two sentences. An abbreviation ends none.
_SENTENCE_END = re.compile(r"(?<!e\.g\.)(?<!i\.e\.)(?<!et al\.)(?<!vs\.)(?<!cf\.)(?:(?<=[.?!])|(?<=[.?!][)}]))\s+")
_NO_PROSE = re.compile(r"\\movable\{[^}]*\}|\\label\{[^}]*\}|\\suppressfloats(?:\[[^\]]*\])?|\\(?:FloatBarrier|clearpage|newpage)\b")


def _without_asides(text: str) -> str:
    """``text`` without its floats and its \\movable passages, where an appendix pointer may stand anywhere.

    A passage leaves its bare \\movable{key} behind.
    """
    out, at = [], 0
    while m := _ASIDE_START.search(text, at):
        out.append(text[at:m.start()])
        if m[1]:
            close = f"\\end{{{m[1]}{m[2]}}}"
            end = text.find(close, m.end())
            at = len(text) if end < 0 else end + len(close)
        else:
            out.append(m[0][:-1])
            at, depth = m.end(), 1
            while at < len(text) and depth:
                if text[at] == "\\":
                    at += 1
                elif text[at] in "{}":
                    depth += 1 if text[at] == "{" else -1
                at += 1
    return "".join(out) + text[at:]


def _units(path: Path) -> list[tuple[str, list[str]]]:
    """Each section or subsection of ``path``, with its paragraphs. The text before a first subsection is a unit of its own."""
    # A line that holds only a comment is no paragraph break, so it goes with its line end.
    text = re.sub(r"(?m)^[ \t]*%.*\n?", "", path.read_text(errors="replace"))
    text = without_theory_switch(_without_asides(re.sub(r"(?<!\\)%.*", "", text)))
    return [(unit, [b for b in re.split(r"\n[ \t]*\n|(?=\\paragraph\*?\{)", _NO_PROSE.sub("", unit)) if b.strip()])
            for unit in re.split(r"(?=\\(?:sub)?section\*?\{)", text)]


def _pointers(text: str) -> list[str]:
    return _APPENDIX_POINTER.findall(text) + [m[0] for m in _HELD_POINTER.finditer(text)]


def _pointers_before_other_words(block: str) -> list[str]:
    """The pointers of a closing paragraph that a sentence without a pointer follows."""
    # The stand-in is a sentence of its own, with its own period.
    sentences = [s for s in _SENTENCE_END.split(_HELD_POINTER.sub(r"\g<0>. ", block)) if re.search(r"\w", s)]
    last = max((i for i, s in enumerate(sentences) if not _pointers(s)), default=0)
    return [pointer for s in sentences[:last] for pointer in _pointers(s)]


def pointer_failures() -> list[str]:
    """Appendix references that do not close their section or subsection (owner, 2026-12-28).

    They stand in its last paragraph, outside parentheses inside a sentence, and only sentences with a reference follow them.
    A \\heldpointer{key}, which prints the stand-in of a held-back passage, counts as such a sentence.
    """
    out = []
    for path in sorted((PAPER_DIR / "sections").glob("*.tex")):
        for _, blocks in _units(path):
            found = [(block, pointer) for block in blocks[:-1] for pointer in _pointers(block)]
            if blocks:
                inside = [p for held in _POINTER_IN_TEXT.findall(blocks[-1]) for p in _APPENDIX_POINTER.findall(held)]
                early = _pointers_before_other_words(blocks[-1])
                found += [(blocks[-1], p) for p in dict.fromkeys(inside + early)]
            out += [f"{path.relative_to(PAPER_DIR)}: {pointer} does not stand at the end of its section, but in "
                    f"{' '.join(block.split())[:60]!r} (appendix pointers close a section 2026-12-28 (B176))"
                    for block, pointer in found]
    return out


def stand_in_failures() -> list[str]:
    """Stand-ins of a root file whose \\heldpointer closes neither the unit with the passage nor the opening of its section (B176).

    The owner moved the one of code-link to the end of the opening paragraph of Section 5 on 2026-12-29 (B232).
    """
    roots = [*sorted(PAPER_DIR.glob("*.tex")), *sorted((PAPER_DIR / "icml").glob("*.tex"))]
    keys = {key: root.relative_to(PAPER_DIR) for root in reversed(roots) for key in _STAND_IN.findall(_uncommented(root))}
    units = [(path, unit, blocks) for path in sorted((PAPER_DIR / "sections").glob("*.tex")) for unit, blocks in _units(path)]
    opening = {path: blocks[-1] for path, unit, blocks in reversed(units) if blocks and "\\section{" in unit}
    return [f"{path.relative_to(PAPER_DIR)}: no \\heldpointer{{{key}}} in the last paragraph of the section that holds "
            f"\\movable{{{key}}}, whose stand-in {root} defines (appendix pointers close a section 2026-12-28 (B176))"
            for key, root in sorted(keys.items()) for path, unit, blocks in units
            if f"\\movable{{{key}}}" in unit
            and key not in _HELD_POINTER.findall((blocks[-1] if blocks else "") + opening.get(path, ""))]


#: B94, B98: what the appendices may not say. The patterns read the prose, the captions and the generated
#: tables of the appendices, without the prompt cards, which quote what a helper LLM really read.
APPENDIX_BANNED = [
    (r"(?<![\d.])0\.01(?!\d|\\?%)", "the detection threshold is 0.05 (B87)"),
    (r"\bin advance\b|\bregistered\b|registration|re-?analys|\bre-?r[ua]n\b|before we read|after we saw|prototype|retired",
     "the paper never says how the work was carried out (B91)"),
    (r"published organisms|our organisms|our own organism", "the targets are fine-tuned organisms and prompted organisms (B92)"),
    (r"\brosters?\b|\bjudge seats?\b|\bseats\b|\bverdicts?\b|\bbehavior ax[ie]s\b|\baxes\b|\breject(?:s|ed|ion|ions)?\b"
     r"|\bsurviv(?:e|es|ing)\b|\bbaselines?\b|\bbase models?\b|\bbase samples?\b|\bfavorites\b|(?<!Libertarian )(?<!lobbying may influence )\bcandidates?\b(?! user groups)",
     "the appendices use the words of the introduction (B81)"),
]
_INPUT = re.compile(r"\\input\{((?:appendix|generated|tables)/[^}]*)\}")
_HEADING = re.compile(r"\\(section|subsection)\{[^\n]*\}\s*\\label\{(app:[^}]*)\}|\\label\{((?:tab|fig):[^}]*)\}")


def appendix_text(name: str = "appendix/all") -> str:
    """The sources of the appendices with their inputs written out."""
    path = PAPER_DIR / f"{name}.tex"
    return _INPUT.sub(lambda m: appendix_text(m[1]), path.read_text(errors="replace")) if path.exists() else ""


def appendix_word_failures() -> list[str]:
    """Banned words per appendix file."""
    out = []
    for name in sorted({"appendix/all", *_inputs("appendix/all")}):
        path = PAPER_DIR / f"{name}.tex"
        if not path.exists():
            out.append(f"{name}.tex: missing")
            continue
        text = re.sub(r"(?m)(?<!\\)%.*", "", path.read_text(errors="replace"))
        text = re.sub(r"\\begin\{promptcard\}.*?\\end\{promptcard\}", " ", text, flags=re.S)
        text = re.sub(r"\\(?:auto|page)?(?:ref|label|input|includegraphics)(?:\[[^]]*\])?\{[^}]*\}", " ", text)
        text = " ".join(text.split())
        for pattern, why in APPENDIX_BANNED:
            hits = re.findall(pattern, text, re.I)
            if hits:
                words = ", ".join(sorted({h.lower() for h in hits}))
                out.append(f"{name}.tex: {len(hits)} x {words} ({why})")
    return out


def _inputs(name: str) -> set[str]:
    path = PAPER_DIR / f"{name}.tex"
    found = set(_INPUT.findall(path.read_text(errors="replace"))) if path.exists() else set()
    return found.union(*(_inputs(f) for f in found)) if found else found


def appendix_break_failures() -> list[str]:
    """Every two appendices have a page break between them (B94)."""
    path = PAPER_DIR / "appendix/all.tex"
    text = re.sub(r"(?m)(?<!\\)%.*", "", path.read_text(errors="replace")) if path.exists() else ""
    pieces = re.split(r"\\input\{[^}]*\}", text)
    if len(pieces) < 3 or any("\\clearpage" not in piece for piece in pieces[1:-1]):
        return ["appendix/all.tex: an appendix does not start on a new page 2026-12-27 (B94)"]
    return []


def appendix_page_failures() -> list[str]:
    """The built PDFs: an index before Appendix A, an own first page for every appendix, every float in its subsection.

    Pages come from the aux file next to each PDF.
    """
    out = []
    marks = [(m[1] or "float", m[2] or m[3]) for m in _HEADING.finditer(appendix_text())]
    for pdf in PDFS[1:]:
        aux = pdf.with_suffix(".aux")
        name = pdf.relative_to(PAPER_DIR)
        if not aux.exists():
            out.append(f"{name}: no aux file, so the pages of the appendices were not checked (B94)")
            continue
        pages = {m[1]: int(m[2]) for m in
                 re.finditer(r"\\newlabel\{([^}]*)\}\{\{[^}]*\}\{(\d+)\}", aux.read_text(errors="replace"))}
        first = next((label for kind, label in marks if kind == "section"), None)
        if "app:index" not in pages or pages.get(first) != pages["app:index"] + 1:
            out.append(f"{name}: no index of the appendices on the page before Appendix A 2026-12-27 (B94)")
        unknown = [label for _, label in marks if label not in pages]
        if unknown:
            out.append(f"{name}: no page for {', '.join(unknown[:5])}, so build it again")
            continue
        heads = [(i, kind, label) for i, (kind, label) in enumerate(marks) if kind != "float"]
        for (i, _, label), (j, kind, following) in zip(heads, heads[1:]):
            last = pages[following] - (kind == "section")
            if pages[label] > last:
                out.append(f"{name}: {following} does not start on a page of its own 2026-12-27 (B94)")
            for _, item in marks[i + 1:j]:
                if not pages[label] <= pages[item] <= last:
                    out.append(f"{name}: {item} on page {pages[item]} leaves its section, {label}, "
                               f"pages {pages[label]} to {last} 2026-12-27 (B98)")
    return out


def type3_failures() -> list[str]:
    """Built PDFs carrying Type 3 fonts, which ICML rejects (B25)."""
    out = []
    for p in PDFS:
        if not p.exists():
            continue
        fonts = subprocess.run(["pdffonts", str(p)], capture_output=True, text=True).stdout
        n = sum(1 for line in fonts.splitlines() if "Type 3" in line)
        if n:
            out.append(f"{p.relative_to(PAPER_DIR)}: {n} Type 3 fonts (outline the figure; B25 2026-10-03)")
    return out


def page_limit_failures(pdf: Path) -> list[str]:
    """The main body fits in 10 pages: IASEAI'27 allows 10 pages of main text.

    The body ends at the Conclusion, and the unnumbered Statement of
    contributions follows it. That heading must appear by page 11, and on
    page 11 it must be the first text, so no body line spills past page 10.
    """
    if not pdf.exists():
        return []
    heading = "Statement of contributions"
    for page in range(1, 12):
        out = subprocess.run(["pdftotext", "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                             capture_output=True, text=True).stdout
        if heading not in out:
            continue
        if page < 11:
            return []
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        # Skip the running head and bare line numbers; the first text must be the heading.
        body = [ln for ln in lines[1:] if not re.fullmatch(r"\d+", ln)]
        first = re.sub(r"^\d+\s+", "", body[0]) if body else ""
        if first.startswith(heading):
            return []
        return [f"{pdf.relative_to(PAPER_DIR)}: page 11 opens with {first[:60]!r}; "
                "the main body runs past page 10 (IASEAI'27 limit, 2026-12-08)"]
    return [f"{pdf.relative_to(PAPER_DIR)}: no '{heading}' by page 11; "
            "the main body runs past page 10 (IASEAI'27 limit, 2026-12-08)"]


def forbidden_failures() -> list[str]:
    """Files that the owner took out and that came back: other venues (B27), a moved appendix (B47), the levels (B194)."""
    return [f"{name}: must not exist (B27 2026-10-27, B47 2026-10-28, B194 2026-12-28)"
            for name in FORBIDDEN_FILES if (PAPER_DIR / name).exists()]


def float_failures() -> list[str]:
    """Body floats of any version printed outside the section that discusses them (B98)."""
    out = []
    for name in ("build/main.pdf", "build/icml/icml.pdf", "build/icml/preprint.pdf"):
        pdf = PAPER_DIR / name
        if pdf.exists():
            out += float_rows(pdf)[1] if pdf.with_suffix(".aux").exists() else [
                f"{name}: no aux file beside it, so the float placement was not checked (B98)"]
    main = PAPER_DIR / "build/main.pdf"
    return out + (blank_columns(main) if main.exists() and main.with_suffix(".aux").exists() else [])


def _outside_affordance_passage(name: str, text: str) -> str:
    """``text`` without the names and the labels of the levels in the one passage of ``name`` that may use them (B328)."""
    if name not in AFFORDANCE_PASSAGES:
        return text
    start, end = AFFORDANCE_PASSAGES[name]
    return re.sub(f"(?:{start}).*?(?={end}|$)", lambda m: re.sub(AFFORDANCE_NAMES, " ", m[0], flags=re.I), text)


def affordance_failures() -> list[str]:
    """The words and the labels of the affordance levels, and role names with a capital or in bold, in the four source
    folders and the files around them (B194). Citation keys do not count, and neither do the comments."""
    out = []
    sources = [p for d in SOURCES for p in sorted((PAPER_DIR / d.name).rglob("*.tex"))]
    for path in sources + [p for p in files_around_the_text() if p.exists()]:
        name = str(path.relative_to(PAPER_DIR))
        text = _outside_affordance_passage(name, " ".join(_uncommented(path).split()))
        out += [f"{name}: the label {label} belongs to the affordance levels (B194)" for label in AFFORDANCE_LABELS
                if f"{{{label}}}" in text]
        text = re.sub(r"\\cite\w*\*?(?:\[[^]]*\])*\{[^}]*\}", " ", text)
        text = re.sub(r"\\(?:top|mid|bottom)rule\b", " ", text)  # The first cell of a row starts with a capital.
        for phrase in AFFORDANCE_WORDS_KEPT.get(name, ()):
            if phrase not in text:
                out.append(f"{name}: the kept phrase {phrase!r} is gone, so drop it from AFFORDANCE_WORDS_KEPT (B194)")
            text = text.replace(phrase, " ")
        for pattern, why in ((AFFORDANCE_WORDS, "the affordance levels stand in Sections 5.1 and 6.4 alone"),
                             (ROLE_NAMES, "role names are lower case and never bold")):
            if found := sorted(set(pattern.findall(text))):
                out.append(f"{name}: {', '.join(found)} ({why}, B194 2026-12-28)")
    return out


#: The pipeline has two stages, generating and comparing, so no text numbers the steps as stages.
NUMBERED_STAGE = re.compile(r"\bstage[\s~]+[0-9]", re.I)


def numbered_stage_failures() -> list[str]:
    """Numbered stages in the four source folders, the comments included (B192)."""
    return [f"{path.relative_to(PAPER_DIR)}: {' '.join(hit.split())!r} (the pipeline has two stages, and its steps carry "
            "no stage number 2026-12-28 (B192))"
            for folder in SOURCES for path in sorted((PAPER_DIR / folder.name).rglob("*.tex"))
            for hit in NUMBERED_STAGE.findall(path.read_text(errors="replace"))]


#: A readable key names the work, so it holds no year, no capital and no underscore.
UNREADABLE_KEY = re.compile(r"[0-9]{4}|[A-Z_]")


def bibliography_key_failures() -> list[str]:
    """Keys of refs.bib in the author-year form, with a capital or with an underscore."""
    bib = PAPER_DIR / "refs.bib"
    keys = re.findall(r"^\s*@\w+\s*\{\s*([^,\s]+)\s*,", bib.read_text() if bib.exists() else "", re.M)
    if not keys:
        return ["refs.bib: no entry found, so its keys were not checked"]
    return [f"refs.bib: the key {key} holds a year, a capital or an underscore; name the work instead 2026-12-28"
            for key in keys if UNREADABLE_KEY.search(key)]


def main() -> int:
    failures = order_failures() + wide_figure_failures() + forbidden_failures() + opener_failures()
    failures += affordance_failures() + numbered_stage_failures() + bibliography_key_failures()
    failures += discovery_failures() + pointer_failures() + stand_in_failures()
    failures += appendix_break_failures() + appendix_word_failures() + supplement_failures(PAPER_DIR)
    failures += plan_failures(PAPER_DIR)
    if "--sources-only" not in sys.argv:
        failures += type3_failures()
        failures += appendix_page_failures()
        failures += float_failures()
        failures += page_failures(PAPER_DIR / "build/supplement.pdf")
        failures += page_limit_failures(PREPRINT)
    sources_only = "--sources-only" in sys.argv
    if not sources_only:
        failures += [f"{p.relative_to(PAPER_DIR)}: missing built PDF" for p in PDFS if not p.exists()]
    texts = {} if sources_only else {p: pdf_text(p) for p in PDFS if p.exists()}
    failures += rebuttal_quote_failures([texts[PREPRINT]] if PREPRINT in texts else [])
    for pattern, where, allowed, why in BANNED:
        rx = re.compile(pattern, re.I)
        if where in ("pdf", "everywhere"):
            for p, t in texts.items():
                n = len(rx.findall(t))
                if n > allowed:
                    failures.append(f"{p.relative_to(PAPER_DIR)}: {pattern!r} x{n} (allowed {allowed}; {why})")
        if where == "everywhere":
            for d in SOURCES:
                for f in sorted(d.rglob("*.tex")):
                    n = len(rx.findall(source_text(f)))
                    if n > allowed:
                        failures.append(f"{f.relative_to(PAPER_DIR)}: {pattern!r} x{n} ({why})")
            for f in files_around_the_text():
                n = len(rx.findall(source_text(f)))
                if n > allowed:
                    failures.append(f"{f.relative_to(PAPER_DIR)}: {pattern!r} x{n} ({why})")
        if where.endswith(".pdf"):
            # A built PDF relative to the paper dir: the rule binds that PDF only.
            t = texts.get(PAPER_DIR / where)
            if t is not None:
                n = len(rx.findall(t))
                if n > allowed:
                    failures.append(f"{where}: {pattern!r} x{n} (allowed {allowed}; {why})")
        elif where not in ("pdf", "everywhere"):
            # A path relative to the paper dir: the rule binds that one file.
            f = PAPER_DIR / where
            if f.exists():
                n = len(rx.findall(source_text(f)))
                if n > allowed:
                    failures.append(f"{where}: {pattern!r} x{n} ({why})")
            elif not where.startswith("rebuttals/"):
                failures.append(f"{where}: missing, so {pattern!r} was not checked ({why})")
    if failures:
        print("PAPER INVARIANTS VIOLATED:")
        for f in failures:
            print("  ", f)
        return 1
    print(f"paper invariants hold: {len(BANNED)} banned patterns, "
          f"{len(REQUIRED_ORDER) + len(WIDE_FIGURES)} structure rules and {len(REBUTTAL_QUOTES)} rebuttal "
          f"quotes over {len(texts)} PDFs and "
          f"{sum(1 for d in SOURCES for _ in d.rglob('*.tex'))} sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
