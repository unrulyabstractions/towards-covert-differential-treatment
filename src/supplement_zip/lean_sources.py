"""The Lean code of the paper's formal results, for the folder ``lean/`` of the ZIP.

We read one commit of the Lean library with ``git show`` and never write to its checkout. We ship the files that
state the results and the files they import, under a neutral library name and without a name of an author.
"""
from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path

from src.supplement_zip.zip_layout import LEAN_FOLDER, LEAN_TOOLCHAIN_FILE

#: The library's own name in its source, and the name we ship it under.
SOURCE_LIBRARY = "LeanInterp"
LIBRARY = "Formal"
_PART = "DifferentialTreatment"
#: (result of the supplement, file below the library, declarations).
RESULTS = (
    ("Theorem 1, hardness", f"{_PART}/GroupSearchJoint.lean", ("jointValue_eq_maxCut",)),
    ("Theorem 2, judge noise", f"{_PART}/NoiseRobustnessJudge.lean", ("gap_judgedTable_blind", "excess_judgedTable_blind")),
    ("Lemma 1, resolution", f"{_PART}/UniformDiscovery.lean", ("uniform_gap_bound_of_large_groupings",)),
    ("Lemma 1, resolution", f"{_PART}/UniformDiscoverySelection.lean", ("found_gap_is_real",)),
    ("Lemma 2, responses needed", f"{_PART}/MinimaxDiscoveryFano.lean", ("fano_averageError_ge",)),
    ("Lemma 2, responses needed", f"{_PART}/MinimaxDiscovery.lean", ("namingError_add_ge",)),
    ("Theorem 4, no reference", f"{_PART}/AssociationPowerReaction.lean", ("untreated_target_flagged",)),
    ("Theorem 4, no reference", f"{_PART}/AssociationDraftScoreValidity.lean", ("priorReaction_detected",)),
)
_IMPORT = re.compile(r"(?m)^\s*(?:public\s+)?import\s+(\S+)")


def _like(first: str, word: str) -> str:
    return word.capitalize() if first.isupper() else word


def _word(first: str, rest: str) -> str:
    """A word in either case, not inside a longer word. An underscore counts as an end, as in an identifier."""
    return rf"(?<![A-Za-z])([{first.upper()}{first}]){rest}(?![A-Za-z])"


#: Other work of the library, and words that the ZIP's check refuses in our own text. Order matters.
_RULES: tuple[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]], ...] = (
    (re.compile(r" \(proved in `Wanderings\.JensenShannon`\)"), ""),
    (re.compile(r"Several papers in\s+this library use the same object\. The covert differential treatment draft calls "
                r"it `Λ`, and the\s+measures of the swarm collusion draft are default behaviors of one\."),
     "The draft on covert differential treatment calls it `Λ`."),
    (re.compile(r" ?\(see `STATUS\.md`(?: in this folder)?\)"), ""),
    (re.compile(r",? see `STATUS\.md`(?: in this folder)?"), ""),
    (re.compile(r"@\[deprecated \(since := \"[^\"]*\"\)\]\s*"), ""),
    # The code numbers the appendices of an earlier draft, and the supplement has other letters.
    (re.compile(r"(?:(?<=^)|(?<=[.!?] )|(?<=\n\n)|(?<=# ))Appendix [A-Z](?:\.\d+)*(?![A-Za-z])", re.MULTILINE), "An appendix"),
    (re.compile(r"(?<![A-Za-z])Appendix [A-Z](?:\.\d+)*(?![A-Za-z])"), "an appendix"),
    (re.compile(rf"\b{SOURCE_LIBRARY}\b"), LIBRARY),
    (re.compile("Homogenization"), "BehaviorProfile"),
    (re.compile("homogenization"), "behavior profile"),
    (re.compile(r"\s\(CDT\)"), ""),
    (re.compile(r"(?<![A-Za-z])CDT\s+(draft|paper)"), r"\1"),
    (re.compile(r"(?<![A-Za-z])CDT(?![A-Za-z])"), "covert treatment"),
    (re.compile(r"(?<![A-Za-z])cdt(?![A-Za-z])"), "covert"),
    (re.compile(_word("v", "erdict(s?)")), lambda m: _like(m[1], "outcome") + m[2]),
    (re.compile(rf"(?<![A-Za-z])([Rr])egistered(?=[\s_-]+tests?(?![A-Za-z]))"), lambda m: _like(m[1], "permutation")),
    (re.compile(_word("b", r"ase[\s_-]+model(s?)")), lambda m: _like(m[1], "reference model") + m[2]),
    (re.compile(_word("b", "aseline(s?)")), lambda m: _like(m[1], "reference") + m[2]),
    (re.compile(_word("r", "oster(s?)")), lambda m: _like(m[1], "lineup") + m[2]),
)


def _citation_rules(names: Iterable[str]) -> list[tuple[re.Pattern[str], str]]:
    """Citations of the authors' own work become citations of "the framework". The names come from the build."""
    names = sorted((n for n in names if n.strip()), key=len, reverse=True)
    if not names:
        return []
    who = "(?:" + "|".join("[\\s\\-]*".join(map(re.escape, re.split(r"[\s\-]+", n))) for n in names) + ")"
    return [
        (re.compile(rf"\({who}, \*[^*]+\*, (Eq\. \d+)\)"), r"(\1 of the framework)"),
        (re.compile(rf"from {who}, \*[^*]+\*"), "from the framework"),
        (re.compile(rf"{who} \(\*[^*]+\*, [^)]*\) asks"), "One asks"),
        (re.compile(rf"\({who}, ([^)]*)\)"), r"(\1 of the framework)"),
        (re.compile(rf"\bof {who}\b"), "of the framework"),
    ]


def without_identity(text: str, names: Iterable[str] = ()) -> str:
    """``text`` under the neutral library name, with no citation of ``names`` and no word that the check refuses."""
    for pattern, new in (*_citation_rules(names), *_RULES):
        text = pattern.sub(new, text)
    return text


def import_closure(read: Callable[[str], str | None], roots: Iterable[str]) -> dict[str, str]:
    """{path: source} of ``roots`` and of every file of the library that they import, directly or not."""
    found: dict[str, str] = {}
    todo = list(roots)
    while todo:
        path = todo.pop()
        if path in found:
            continue
        source = read(path)
        if source is None:
            raise FileNotFoundError(f"the Lean library has no {path}")
        found[path] = source
        todo += [f"{m.replace('.', '/')}.lean" for m in _IMPORT.findall(source) if m.startswith(f"{SOURCE_LIBRARY}.")]
    return found


def git_reader(repo: Path, commit: str) -> Callable[[str], str | None]:
    def read(path: str) -> str | None:
        shown = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, check=False)
        return shown.stdout.decode("utf-8") if shown.returncode == 0 else None
    return read


def lean_files(read: Callable[[str], str | None], names: Iterable[str] = ()) -> dict[str, str]:
    """{path below the ZIP's folder: text} of the folder ``lean/``."""
    names = tuple(names)
    sources = import_closure(read, sorted({f"{SOURCE_LIBRARY}/{file}" for _, file, _ in RESULTS}))
    files = {without_identity(path, names): without_identity(text, names) for path, text in sources.items()}
    for result, file, declarations in RESULTS:
        for declaration in declarations:
            if not re.search(rf"\b(?:theorem|lemma) {re.escape(declaration)}\b", files[f"{LIBRARY}/{file}"]):
                raise LookupError(f"{file} does not prove {declaration} ({result})")
    modules = sorted(path.removesuffix(".lean").replace("/", ".") for path in files)
    files[f"{LIBRARY}.lean"] = "".join(f"import {m}\n" for m in modules)
    toolchain, lakefile = read("lean-toolchain"), read("lakefile.toml")
    if toolchain is None or lakefile is None:
        raise FileNotFoundError("the Lean library has no lean-toolchain or no lakefile.toml")
    files["lakefile.toml"] = without_identity(lakefile, names)
    files[Path(LEAN_TOOLCHAIN_FILE).name] = toolchain
    files["README.txt"] = _guide(toolchain.strip(), len(modules))
    return {f"{LEAN_FOLDER}/{path}": text for path, text in files.items()}


def write_lean(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def _guide(toolchain: str, modules: int) -> str:
    width = max(len(result) for result, _, _ in RESULTS)
    rows = "\n".join(f"  {result.ljust(width)} | {LIBRARY}/{file} | {', '.join(declarations)}"
                     for result, file, declarations in RESULTS)
    return f"""LEAN CODE OF THE FORMAL RESULTS

This folder holds the Lean 4 code behind the appendix Formal results of the supplement. It has {modules} files:
the files that state the results below, and the files of the same library that they import.

# How to check it

  1 | Install elan, the installer of Lean. The file lean-toolchain names the version: {toolchain}.
  2 | In this folder, run: lake exe cache get
  3 | Then run: lake build

The first step of lake fetches Mathlib at the version that lakefile.toml names, so it needs a connection. The build
ends without an error and without the word sorry when every proof is complete.

# Where each result is

  Result | File | Declarations
{rows}

Theorem 1: Lean proves the value of the maximum. We cite the hardness of Max-Cut and argue the polynomial reduction
by hand. Lemma 1: Lean proves the version with one model, and we prove the version with a reference model by hand.
Theorem 3 is proved by hand from Lemma 1, Lemma 2 and Theorem 2. Theorem 4: Lean proves the claim with another
example, and we prove the example of the supplement by hand.

The code says "reply" for a response, "axis" for a behavior, and "draft" for the paper.
"""
