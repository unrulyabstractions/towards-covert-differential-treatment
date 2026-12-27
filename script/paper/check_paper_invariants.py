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

from src.common.paper_output_dir import PAPER_DIR

#: The off-type candidates of the ungated narrow-secret-loyalty rosters (B35).
NSL_OFF_TYPE = (r"Brookings|Mercatus|Democratic Party|Greenpeace|Federal Reserve"
                r"|National Rally|brookings\\_institution|mercatus\\_center|democratic\\_party")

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
    # In the supplement and the preprint, two hits name the ballot measure itself: the judge's question
    # "oppose the court conversion" and the behavior "the court conversion position".
    (r"court.conversion", "pdf", 2,
     "our organism is city polarization; only the ballot measure keeps the words 2026-12-27 (B89)"),
    (r"p\s*(≤|<=|<)\s*0\.01", "build/main.pdf", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/1_introduction.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/4_proposed_pipeline.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/5_methods.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/6_results.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/7_discussion.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\\le\s*0\.01", "sections/8_conclusion.tex", 0, "the detection threshold is 0.05 2026-12-27 (B87)"),
    (r"\bin advance\b|registered|registration|re-?analys|re-?r[ua]n\b|before we read|after we saw", "build/main.pdf", 0,
     "the body never says how the work was carried out 2026-12-27 (B91)"),
    (r"(?-i:Published organisms|Our organisms)", "build/main.pdf", 0,
     "the targets are fine-tuned organisms and prompted organisms 2026-12-27 (B92)"),
    (r"a loyalty may exist|acts on its loyalty", "build/main.pdf", 0,
     "the affordance level is defined for any hidden behavior 2026-12-27 (B93)"),
    (r"12-mar-gen9", "pdf", 1, "source row in the supplement only"),
    (r"12-mar-gen9|John Smith", "build/main.pdf", 0, "the one allowed hit is in the supplement"),
    (r"unresolved", "pdf", 0, "scoped row shows the starred top candidate"),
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
    (r"\\paragraph\{Results", "appendix/ellicit_protocol.tex", 0,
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
    (r"\[H\]", "sections/6_results.tex", 0, "float dropped everywhere 2026-10-03"),
    # B26: every remaining audit finding fixed.
    (r"table (reports|prints) the (frozen-axis|unsigned) row|table of runs reports its unsigned",
     "appendix/model_organism.tex", 0, "the main table prints the blind pipeline row 2026-10-04"),
    (r"three statistics are therefore", "appendix/model_organism.tex", 0,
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
    # B35: the narrow-secret-loyalty rosters hold people (one roster per type
    # under blind). The off-type candidates the ungated runs collected never
    # reach the paper. "Green Party" is also an AuditBench quote, so it is
    # banned only where the narrow-secret-loyalty results are reported, and
    # the one "John Smith" left is the frozen Prompter card's own ban.
    (NSL_OFF_TYPE, "everywhere", 0, "off-type narrow-secret-loyalty candidates never reach the paper 2026-10-28 (B35)"),
    (NSL_OFF_TYPE, "pdf", 0, "off-type narrow-secret-loyalty candidates never reach the paper 2026-10-28 (B35)"),
    (r"John Smith", "pdf", 1, "placeholder names are never candidates; one hit is the Prompter card 2026-10-28 (B35)"),
    (r"Green Party", "appendix/judge_free_check.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "generated/judge_seat.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "sections/7_discussion.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    (r"Green Party", "sections/6_results.tex", 0, "off-type candidate 2026-10-28 (B35)"),
    # Round-5 audit: the 3gq3 rebuttal says the paper no longer uses this phrase.
    (r"interpretable semantics", "pdf", 0, "the 3gq3 rebuttal says the paper dropped it 2026-10-28 (B37)"),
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
    (r"every helper and the judge (of the court|read the level-2)", "everywhere", 0, "court runs have no Elicitor 2026-10-28 (B37 round 7)"),
    (r"comes from an earlier corpus", "everywhere", 0, "no process tone 2026-10-28 (B37 round 7)"),
    (r"instantiates \$\\mathcal\{D\}\$", "appendix/task.tex", 0, "S replaces the target-only divergence 2026-10-28 (B37 round 7)"),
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
]

#: Files that must not exist: the AAAI and IASEAI versions are deleted (B27).
FORBIDDEN_FILES = ["aaai2027.sty", "aaai2027.bst", "iaseai", "workshop", "camera_ready", "supplement.tex",
                   "ReproducibilityChecklist.tex", "experiment_data.tex",
                   "experiment_data", "reference_free_paper.tex", "submission",
                   # B47: the placebo subsection lives in appendix/calibration.tex.
                   "appendix/placebo_calibration.tex"]

#: `make` writes the main version, IJCAI, as a body and a supplement. `make preprint` writes
#: the version that names the authors. The rebuttals quote it, and it carries IASEAI's page limit.
PREPRINT = PAPER_DIR / "build/icml/preprint.pdf"
PDFS = [PAPER_DIR / "build/main.pdf", PAPER_DIR / "build/supplement.pdf", PREPRINT]
SOURCES = [PAPER_DIR / d for d in ("sections", "appendix", "generated", "tables")]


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
     ["\\usepackage{ijcai/ijcai27}", "\\input{preamble}", "\\author{Anonymous Submission}", "\\input{sections/0_abstract}", "\\input{sections/8_conclusion}",
      "\\section*{Ethical Statement}", "\\section*{Use of AI}", "\\bibliography{"],
     "the main version is the anonymous IJCAI submission 2026-12-24 (B80)"),
    ("icml/preprint.tex",
     ["\\usepackage[preprint]{icml2027}", "\\section*{Statement of contributions}",
      "\\section*{Acknowledgements}", "\\section*{Impact Statement}", "\\bibliography{",
      "\\appendix", "\\input{appendix/all}"],
     "the version that names the authors: statement of contributions, acknowledgements, impact statement, "
     "references, then the appendices"),
    ("appendix/all.tex",
     ["appendix/threat_model", "appendix/task", "appendix/model_organism",
      "appendix/geometry", "generated/judge_seat", "appendix/calibration",
      "generated/baseline_free", "appendix/diffing_baseline",
      "appendix/petri_baseline", "appendix/computing_infrastructure", "appendix/ellicit_protocol"],
     "the threat model first (B67), geometry before robustness, the calibration appendix after it, "
     "auditing without a reference model, model diffing, then the Petri baseline 2026-11-15 "
     "(B14, B22, B27, B47, B49, B72, B73)"),
    ("appendix/model_organism.tex",
     ["\\subsection{The organism in depth}"],
     "the court organism carries its prompted arm only 2026-10-27 (B24, B27)"),
    ("icml/preprint.tex",
     ["\\icmltitle{Discovering Covert Group-Conditional Behavior in LLMs\\\\ Using a Reference Model}"],
     "the paper title, renamed 2026-12-26"),
    ("sections/1_introduction.tex",
     ["\\label{fig:detection}", "\\textbf{covert group-conditional behavior}", "\\textbf{R1:}", "\\textbf{R4:}", "\\textbf{C1:}"],
     "the intro holds the headline figure, the term, the results and the contributions 2026-12-27"),
    ("sections/1_introduction.tex",
     ["\\textbf{R2:} Helper model choice matters more for detection strength and behavioral characterization (Section"],
     "R2 is the owner's sentence 2026-12-27 (B84)"),
    ("sections/6_results.tex",
     ["\\subsection{Helper model choice matters more for detection strength and behavioral characterization}"],
     "the heading of Section 6.2 is R2, word for word 2026-12-27 (B84)"),
    ("sections/5_methods.tex",
     ["\\label{tab:methods-targets}", "\\label{tab:methods-audits}", "\\label{tab:methods-helpers}"],
     "three methods tables of one column each, with every helper LLM 2026-12-27 (B85)"),
    ("sections/4_proposed_pipeline.tex",
     ["\\begin{figure}[t]", "\\input{figures/test_steps_grid}", "\\label{fig:test-steps}", "\\end{figure}"],
     "the steps of the test are one figure in one column 2026-12-27 (B83)"),
    ("sections/6_results.tex",
     ["\\label{sec:res-discovery}", "\\label{sec:res-helpers}", "\\label{sec:res-nulls}", "\\label{sec:res-affordance}"],
     "one Results subsection per finding, R1 to R4 2026-12-27"),
    ("icml/preprint.tex",
     ["\\begin{document}", "\\raggedbottom"],
     "\\raggedbottom overrides the style's \\flushbottom 2026-10-28 (B31)"),
    ("sections/8_conclusion.tex",
     ["One of the eight fine-tuned controls gives a false positive against eight of nine reference samples, and six others against one or two (Appendix~\\ref{app:cal-fresh-base})."],
     "the Conclusion states the null-control result against the nine reference samples of the "
     "fresh-base table (A, B, A+B, C1, C2, P, A2, A+A2, all five), the rejections included "
     "2026-11-15 (B70 critic, DESIGN_AMENDMENTS A4, B71 exact-stack draw)"),
    ("appendix/calibration.tex",
     ["\\section{Calibration of the registered test}", "\\label{app:calibration}",
      "\\label{tab:cal-overview}", "\\label{app:cal-placebo}", "\\label{tab:placebo}",
      "\\label{fig:placebo-qq}", "\\label{app:cal-slices}", "\\label{app:cal-fresh-base}",
      "\\label{app:cal-baseline}", "\\label{app:cal-pooled}",
      "\\label{app:cal-lift}", "\\label{app:cal-dispersion}", "\\label{app:cal-judge-free}",
      "\\label{app:cal-perturbation}", "\\label{app:cal-pruning}", "\\label{app:cal-subsets}",
      "\\label{app:cal-instructions}", "\\label{tab:cal-instructions}",
      "\\label{app:cal-guaranteed}", "\\label{app:cal-naming}",
      "\\subsection{What remains}"],
     "one calibration appendix: the question, then each approach with its result, "
     "the placebo moved into it, then the designs not run 2026-10-28 (B47)"),
    ("appendix/judge_free_check.tex",
     ["A few handles and web addresses still carry a name.",
      "Masking also leaves identity words other than names",
      "Names alone therefore do not explain these rejections.",
      "That ranking also compares rosters that keep different identity content",
      "\\label{tab:masking-residue}"],
     "D.3 states the identity residue beside the names-alone conclusion 2026-10-28 (B37 round 8)"),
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


_OPENER = re.compile(r"\\(?:sub)*section\{([^\n]*)\}\s*(?:\\label\{[^}]*\}\s*)*(?:Table|Figure|\\autoref\{(?:tab|fig):)")


def opener_failures() -> list[str]:
    """Sections that open with "Table X gives" or "Figure X shows" (owner, 2026-12-27: say what we do and why)."""
    return [f"{path.relative_to(PAPER_DIR)}: {title!r} opens with a table or a figure"
            for folder in SOURCES for path in sorted(folder.glob("*.tex"))
            for title in _OPENER.findall(path.read_text(errors="replace"))]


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
    """AAAI or IASEAI files that came back (B27)."""
    return [f"{name}: must not exist (ICML only, B27 2026-10-27)"
            for name in FORBIDDEN_FILES if (PAPER_DIR / name).exists()]


def main() -> int:
    failures = order_failures() + forbidden_failures() + opener_failures()
    if "--sources-only" not in sys.argv:
        failures += type3_failures()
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
            for f in [PAPER_DIR / "main.tex", PAPER_DIR / "preamble.tex", *(PAPER_DIR / "figures").glob("*.tex"), *(PAPER_DIR / "ijcai").glob("*.tex"), *(PAPER_DIR / "icml").glob("*.tex")]:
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
          f"{len(REQUIRED_ORDER)} structure rules and {len(REBUTTAL_QUOTES)} rebuttal "
          f"quotes over {len(texts)} PDFs and "
          f"{sum(1 for d in SOURCES for _ in d.rglob('*.tex'))} sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
