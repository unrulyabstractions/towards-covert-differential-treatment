"""The rules for the prose of the appendices (B114, 2026-12-27).

    python script/paper/supplement_rules.py

The owner: "CLEAN, ORGANIZED, MINIMAL, NO CHATBOT LANGUAGE, HIERCHICHAL, READABLE, ACCESSIBLE".
Five checks read the prose of appendix/*.tex. Prompt cards, verbatim blocks, quotes, equations and table
bodies are left out. Captions and headings count for the wording and not for the lengths.
Three more hold the plan of the supplement: its appendices in order, their words, and its pages.
check_paper_invariants.py calls failures(), plan_failures() and page_failures(). Run as a script, this file
prints every hit with its line.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.common.paper_output_dir import PAPER_DIR

#: An appendix says in a few sentences what it does, and its subsections hold the rest.
MAX_OPENING_SENTENCES = 4
#: The author's paragraphs have a median of 4 to 8 sentences, by source, and a mean sentence of 16.6 words.
#: The limit is the top of that range, in sentences and in words.
MAX_PARAGRAPH_SENTENCES = 8
MAX_PARAGRAPH_WORDS = 133
#: The heading commands an appendix may use. Extend it only when the outline of the supplement says so.
HEADINGS = {"section", "subsection", "paragraph"}

#: The appendices in the plan's order: file, title, label, and the most words of prose. Each limit is the count
#: of 2026-12-27 plus a tenth. A new result replaces words before it raises a limit.
#: Two limits rose by four and three words on 2026-12-29, when three sentences became exact.
PLAN = [
    ("full_pipeline_results", "Results of the full pipeline", "app:full-pipeline", 20),
    ("helper_llms", "Pipeline steps and prompts", "app:protocol", 1251),
    ("audit_settings", "Target LLMs and audit settings", "app:audit-settings", 601),
    ("results_audits", "Results per target LLM", "app:verdicts", 1390),
    ("helper_choice", "Choice of helper LLMs", "app:helper-choice", 532),
    ("false_positives", "False positives and robustness", "app:calibration", 1484),
    ("other_methods", "Other auditing methods", "app:other-methods", 1026),
    ("formal_results", "Formal results", "app:formal-results", 2512),
]
#: The pages with the index, the references and the checklist.
#: Four of them are the appendix of formal results, which the owner added 2026-12-31.
#: The tables of every audit grew with the sixteen audits that joined the main results.
MAX_SUPPLEMENT_PAGES = 45

_X = r"(?:Table|Figure|Section|Appendix|Equation) X"
_METHOD = r"(?:tests?|methods?|pipelines?|statistics?|checks?|audits?|diffing|Equation X|Table X|Figure X)"

#: (name, pattern, uses allowed per file). ^ is the start of a sentence and $ its end. The patterns run on one
#: sentence at a time. In 14,500 words of the author's own prose, each construction occurs at most a few times.
PHRASES = [
    ("ornate connective", r"\b(?:thereby|wherein|whereby|moreover|furthermore|hence)\b", 0),
    ("stock phrase", r"\b(?:for example|in order to|as a reminder|stands? as|plays? an? (?:\w+ )?role|when it comes to"
                     r"|it is (?:also )?(?:worth|important)|worth noting|it should be noted|sheds? light)\b", 0),
    ("inflated word", r"\b(?:utili[sz]\w*|facilitat\w*|crucial\w*|pivotal|vital|paramount|comprehensive\w*|seamless\w*"
                      r"|underscor\w*|landscapes?|tapestry|realms?|testament|delv\w+|meticulous\w*)\b", 0),
    ("summary opener", r"^(?:Overall|In summary|In conclusion|To summarize|In short|Notably|Importantly|Crucially)\b", 0),
    ("the point is", r"\bthe (?:key|point|question|answer|takeaway|upshot|lesson|catch) is\b", 0),
    ("cleft", r"^What [^?]*\b(?:is|are|does|do)\b[^?]*$|\b(?:is|are) what\b|^It is [^.]* (?:that|which) ", 0),
    ("clause as subject", r"^(?:Which|How|Whether|Tying|Knowing) [^?,]*$", 0),
    ("X and not Y", r"(?:\band|,) not (?:the|an?|by|in|on|from|to|its|their|what|of|for|with)\b", 0),
    ("not only, not just", r"\bnot (?:only|just|merely|simply)\b", 0),
    ("definition by denial", r"^(?:It|They|This) (?:do(?:es)? not|never|cannot) (?:show|state|count|say|explain|mean|tell|read|detect)s?\b", 0),
    ("result chain", r"^(?:It|They) also\b", 0),
    ("even comparison", r"\bas (?:readily|often|easily|freely) as\b", 0),
    ("stands apart", r"\b(?:stands?|stood|standing) apart\b", 0),
    ("demonstrative subject", r"^This (?:tests?|methods?|checks?|excess|propert\w+|comparison|audit)\b", 0),
    ("signpost", rf"^We (?:extend|list|give|draw|describe|show|print|present)\b[^(]*\b{_X}", 0),
    ("method as a person", rf"\b{_METHOD} (?:never |only |also |cannot )?(?:sees?|reads?|miss(?:es)?|knows?|notices?|hears?"
                           r"|is cautious|is blind)\b", 0),
    ("closing beat", r"\b(?:alone|on (?:its|their) own|by itself)[.]$", 1),
    ("inventory", r"^We have no\b", 0),
    ("aphorism", r"^The (?:\w+ ){1,3}(?:matters?|wins?|helps?|counts?|differs?)[.]$", 0),
    ("We therefore posit", r"\bWe therefore (?:posit|contend|conjecture)\b", 1),
    ("chatty", r"\b(?:let us|let's|here's|don't|can't|won't|isn't|doesn't|dive into|of course|interestingly|surprisingly)\b", 0),
]
_PHRASES = [(name, re.compile(p, re.I if not p.startswith(("^", r"\bWe")) else 0), n) for name, p, n in PHRASES]
#: Captions are often noun phrases ("How the test works."), so this construction counts in paragraphs only.
_PROSE_ONLY = {"clause as subject"}
_EM_DASH = re.compile(r"\u2014|---|\\textemdash|\s(?:--|\u2013)\s")

#: Marks inside the cleaned text: a line break that ends no paragraph, and a paragraph break that is no line.
_LINE, _BREAK = "\x01", "\x02"
_ARG = r"\{((?:[^{}]|\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*)\}"
_FLOATS = "figure|table|wideblock|widetable|widefigure|topfigure|herefigure|heretable|strip"
_CAPTION = re.compile(r"\\caption(?:of\{\w+\})?(?:\[[^]]*\])?" + _ARG)
_ALL_HEADINGS = "part|chapter|section|subsection|subsubsection|paragraph|subparagraph"
_HEADING = re.compile(rf"\\({_ALL_HEADINGS})\*?(?:\[[^]]*\])?" + _ARG)
_INPUT = re.compile(r"\\input\{(appendix/[^}]*)\}")
_ABBREVIATION = r"(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bvs\.)(?<!\bcf\.)(?<!\bFig\.)"
_SENTENCE_END = re.compile(_ABBREVIATION + r"(?:(?<=[.?!])|(?<=[.?!]\))|(?<=[.?!]\"))\s+")


class Block(NamedTuple):
    """A paragraph, a caption, or a heading named by its command."""

    kind: str
    line: int
    text: str

    @property
    def sentences(self) -> list[str]:
        return [s for s in _SENTENCE_END.split(self.text) if re.search(r"\w", s)]

    @property
    def words(self) -> int:
        return len([w for w in self.text.split() if re.search(r"\w", w)])


def _lines(text: str) -> str:
    return _LINE * (text.count("\n") + text.count(_LINE))


def _drop(names: str, text: str, keep: str = "") -> str:
    """An environment gone, with its lines still counted."""
    return re.sub(rf"\\begin\{{((?:{names})\*?)\}}.*?\\end\{{\1\}}", lambda m: keep + _lines(m[0]), text, flags=re.S)


def _float(match: re.Match) -> str:
    """A float as its captions, each a block of its own."""
    out, at = _BREAK, 0
    for cap in _CAPTION.finditer(match[0]):
        out += _lines(match[0][at:cap.start()]) + f"{_BREAK}[caption]{cap[1]}{_BREAK}"
        at = cap.end()
    return out + _lines(match[0][at:]) + _BREAK


def _plain(text: str) -> str:
    """LaTeX as words: a reference is X, a formula is N, a quote is Q."""
    text = re.sub(r"\\(?:label|input|includegraphics|vspace|hspace|setlength)(?:\[[^]]*\])?\{[^}]*\}(?:\{[^}]*\})?", " ", text)
    text = re.sub(r"``.*?''", "Q", text, flags=re.S)
    text = re.sub(r"\\citet\*?(?:\[[^]]*\])*\{[^}]*\}", "Authors", text)
    text = re.sub(r"[~\s]*\\cite[a-z]*\*?(?:\[[^]]*\])*\{[^}]*\}", "", text)
    text = re.sub(r"\\autoref\{(\w+):[^}]*\}", lambda m: {"tab": "Table", "fig": "Figure", "eq": "Equation", "sec": "Section"}.get(
        m[1], "Appendix") + " X", text)
    text = re.sub(r"\\(?:eq|page)?ref\{[^}]*\}", "X", text)
    text = re.sub(r"(?<!\\)\$(?:\\.|[^$\\])*\$", "N", text)
    text = re.sub(r"\\(?:text(?:bf|it|tt|sf|sc|rm)|emph|mbox|uline)(?=\{)", "", text)
    text = re.sub(r"\\(?:[%&_#$'`^\"~=.,;-]|c(?=\{))", lambda m: m[0][1] if m[0][1] in "%&_#$" else "", text)
    text = re.sub(r"\\textemdash\b", "\u2014", text)
    text = re.sub(r"\\[A-Za-z]+\*?(?:\[[^]]*\])?", " ", text)
    text = re.sub(r"\b(Tables|Figures|Sections|Appendices|Equations) X", lambda m: {"Appendices": "Appendix"}.get(m[1], m[1][:-1]) + " X", text)
    text = re.sub(r"[{}\\]", "", text).replace("~", " ")
    return re.sub(r"\s+([.,;:?!])", r"\1", " ".join(text.split()))


def blocks(source: str) -> list[Block]:
    """The paragraphs, captions and headings of a LaTeX source, in order, with their lines."""
    text = re.sub(r"(?m)^[ \t]*%.*\n", _LINE, source)
    text = re.sub(r"(?<!\\)%.*", "", text)
    text = _drop("promptcard|verbatim|lstlisting|quote", text, _BREAK)
    text = _drop("equation|align|gather|multline|displaymath", text, " N ")
    text = re.sub(r"(?<!\\)\\\[.*?\\\]", lambda m: " N " + _lines(m[0]), text, flags=re.S)
    text = _drop("tabular|tabularx|longtable|tikzpicture", text)
    text = re.sub(rf"\\begin\{{((?:{_FLOATS})\*?)\}}.*?\\end\{{\1\}}", _float, text, flags=re.S)
    text = re.sub(r"\\(?:begin|end)\{[^}]*\}(?:\[[^]]*\])?|\\item\b(?:\[[^]]*\])?|\\par\b", _BREAK, text)
    text = _HEADING.sub(lambda m: f"{_BREAK}[{m[1]}]{m[2]}{_BREAK}", text)
    out, line = [], 1
    for piece in re.split(rf"({_BREAK}|\n[ \t{_LINE}]*\n)", text):
        kind = re.match(rf"[\s{_LINE}]*\[(caption|{_ALL_HEADINGS})\]", piece)
        lead = re.match(rf"[\s{_LINE}]*", piece)[0]
        plain = _plain((piece[kind.end():] if kind else piece).replace(_LINE, "\n"))
        if re.search(r"\w", plain):
            out.append(Block(kind[1] if kind else "prose", line + lead.count("\n") + lead.count(_LINE), plain))
        line += piece.count("\n") + piece.count(_LINE)
    return out


def phrase_hits(source: str) -> list[tuple[int, str, str]]:
    """(line of the block, name of the tell, sentence) for every banned phrase beyond its allowance."""
    out = []
    for name, rx, allowed in _PHRASES:
        hits = [(b.line, name, s) for b in blocks(source) if b.kind == "prose" or name not in _PROSE_ONLY
                for s in b.sentences if rx.search(s)]
        out += hits if len(hits) > allowed else []
    return out


def em_dash_hits(source: str) -> list[tuple[int, str, str]]:
    return [(b.line, "em dash", s) for b in blocks(source) for s in b.sentences if _EM_DASH.search(s)]


def paragraph_hits(source: str) -> list[tuple[int, str, str]]:
    return [(b.line, f"{len(b.sentences)} sentences, {b.words} words", b.sentences[0]) for b in blocks(source)
            if b.kind == "prose" and (len(b.sentences) > MAX_PARAGRAPH_SENTENCES or b.words > MAX_PARAGRAPH_WORDS)]


def heading_hits(source: str) -> list[tuple[int, str, str]]:
    return [(b.line, f"\\{b.kind}", b.text) for b in blocks(source) if b.kind not in HEADINGS | {"prose", "caption"}]


def opening_hits(source: str) -> list[tuple[int, str, str]]:
    """Appendices whose text before the first subsection is too long. One with no subsection counts in full."""
    out, title, count = [], None, 0
    for b in [*blocks(source), Block("section", 0, "")]:
        if b.kind in ("section", "subsection"):
            if title and count > MAX_OPENING_SENTENCES:
                out.append((title.line, f"{count} sentences", title.text))
            title, count = (b, 0) if b.kind == "section" else (None, 0)
        elif b.kind == "prose":
            count += len(b.sentences)
    return out


CHECKS = [
    ("chatbot phrases", phrase_hits, "no chatbot language"),
    ("em dashes", em_dash_hits, "the author writes none"),
    ("openings", opening_hits, f"at most {MAX_OPENING_SENTENCES} sentences before the first subsection"),
    ("paragraphs", paragraph_hits, f"at most {MAX_PARAGRAPH_SENTENCES} sentences and {MAX_PARAGRAPH_WORDS} words"),
    ("headings", heading_hits, "sections, subsections and paragraph labels only"),
]


def _with_inputs(path: Path, paper: Path) -> str:
    """The source with the appendix files it inputs written out."""
    return _INPUT.sub(lambda m: _with_inputs(paper / f"{m[1]}.tex", paper), path.read_text(errors="replace")) if path.exists() else ""


def hits(paper: Path = PAPER_DIR) -> dict[str, dict[str, list[tuple[int, str, str]]]]:
    """Every hit, per check and per file of appendix/."""
    files = sorted((paper / "appendix").rglob("*.tex"))
    out = {}
    for name, check, _ in CHECKS:
        # all.tex only inputs the others, so it would count every opening twice.
        out[name] = {}
        for path in (p for p in files if p.name != "all.tex"):
            source = _with_inputs(path, paper) if check is opening_hits else path.read_text(errors="replace")
            if found := check(source):
                out[name][str(path.relative_to(paper))] = found
    return out


def failures(paper: Path = PAPER_DIR) -> list[str]:
    """One line per check and file, for check_paper_invariants.py."""
    if not any((paper / "appendix").rglob("*.tex")):
        return ["appendix/: no source, so the prose of the appendices was not checked (B114)"]
    why = {name: reason for name, _, reason in CHECKS}
    return [f"{file}: {len(found)} x {name}, first on line {min(found)[0]}: {min(found)[1]} ({why[name]}; B114)"
            for name, files in hits(paper).items() for file, found in files.items()]


def plan_failures(paper: Path = PAPER_DIR) -> list[str]:
    """Appendices that leave the plan: another file, order, title or label, or too many words of prose."""
    index = paper / "appendix/all.tex"
    source = re.sub(r"(?m)(?<!\\)%.*", "", index.read_text(errors="replace")) if index.exists() else ""
    found, planned = _INPUT.findall(source), [f"appendix/{name}" for name, *_ in PLAN]
    out = [] if found == planned else [f"appendix/all.tex: inputs {found}, and the plan has {planned} (B114)"]
    for name, title, label, limit in PLAN:
        text = _with_inputs(paper / f"appendix/{name}.tex", paper)
        sections = re.findall(r"(?m)^\\section\{([^\n]*)\}\s*\\label\{([^}]*)\}", text)
        if sections != [(title, label)]:
            out.append(f"appendix/{name}.tex: opens {sections}, and the plan has {[(title, label)]} (B114)")
        words = sum(b.words for b in blocks(text) if b.kind == "prose")
        if words > limit:
            out.append(f"appendix/{name}.tex: {words} words of prose, at most {limit} (B114)")
    return out


def page_failures(pdf: Path) -> list[str]:
    """A supplement that grew past its limit of pages, or that cannot be counted."""
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    pages = re.search(r"(?m)^Pages:\s+(\d+)", info)
    if not pages:
        return [f"{pdf.name}: its pages were not counted (B114)"]
    n = int(pages[1])
    return [f"{pdf.name}: {n} pages, at most {MAX_SUPPLEMENT_PAGES} (B114)"] if n > MAX_SUPPLEMENT_PAGES else []


def main() -> int:
    plan = plan_failures() + page_failures(PAPER_DIR / "build/supplement.pdf")
    print(f"\n== plan: {len(plan)}", *plan, sep="\n")
    total = len(plan)
    for name, files in hits().items():
        n = sum(map(len, files.values()))
        total += n
        print(f"\n== {name}: {n}")
        for file, found in files.items():
            print(f"-- {file}: {len(found)}")
            for line, what, text in sorted(found):
                print(f"   {line}: [{what}] {text}")
    return int(total > 0)


if __name__ == "__main__":
    sys.exit(main())
