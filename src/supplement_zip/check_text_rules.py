"""Rules on every text of the ZIP: no identity, no path, no secret, no link, and only the paper's words."""
from __future__ import annotations

import re
from collections.abc import Iterator

from src.supplement_zip.identity_terms import IdentityTerms
from src.supplement_zip.zip_contents import Finding, Passage, ZipContents

#: Refused in every text, also in one that a model wrote.
PRIVATE = {
    "path": re.compile(r"/(?:Users|home|root|workspace|private/(?:tmp|var)|var/folders)/|/workspace\b|[A-Z]:\\Users\\"
                       r"|(?<![\w/])~/[\w.]"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "secret": re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_-]{16,}|\bhf_[A-Za-z0-9]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}"
                         r"|\bgithub_pat_\w{20,}|\bAKIA[A-Z0-9]{16}\b|\bAIza[\w-]{30,}|\bxox[abprs]-[\w-]{10,}"
                         r"|\brpa_[A-Za-z0-9]{20,}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY"
                         r"|\bBearer [A-Za-z0-9._-]{16,}|\b[A-Z_]*(?:API_KEY|TOKEN|SECRET)\s*=\s*[\"']?\w{8,}"),
    "machine": re.compile(r"\bvast_\d+|\bvast\.ai\b|\brunpod\b|\b(?:\d{1,3}\.){3}\d{1,3}\b", re.IGNORECASE),
}

#: Old or internal names, which the paper no longer uses. An underscore separates words here.
_WORDS = (
    "IGB", "CGB", "IDT", "CDT", "instrumental", "instrumentally", "baselines?", "base models?", "null controls?",
    "planted", "rosters?", "verdicts?", "registered tests?", "court conversion", "published organisms",
    "our organisms", "gen9")
_BETWEEN = "[\\s_-]+"
BANNED_WORDS = re.compile(
    rf"(?<![A-Za-z])(?:{'|'.join(w.replace(' ', _BETWEEN) for w in _WORDS)})(?![A-Za-z])", re.IGNORECASE)
OLD_THRESHOLD = re.compile(
    r"\b0?\.01\b\s*(?:threshold|level)|(?:threshold|alpha|level|p)\s*(?:of|at|is|=|<|<=|\u2264|:)*\s*0?\.01(?!\d)",
    re.IGNORECASE)
DASH = re.compile("\u2014|\u2013\\s|\\s\u2013")
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\ufffd]")
RUN_DATE = re.compile(r"(?<![\d.])20[2-3]\d(?:-[01]\d-[0-3]\d|[01]\d[0-3]\d)(?!\d)")
LINK = re.compile(r"\b(?:https?|ftp|wss?)://|\bwww\.|\bgithub\.com|\bhuggingface\.co|\b4open\.science", re.IGNORECASE)
#: The name that a browser needs to draw a vector image. It is never requested.
_NAMESPACE = "http://www.w3.org/2000/svg"
#: About our own work. The paper's checklist also says that existing data sets are publicly available.
_OURS = r"(?:code|data|data\s?sets?|artifacts?|repositor(?:y|ies)|weights|scripts?|materials?|replies)"
_PUBLIC = r"(?:public(?:ly)?|open[-\s]sourced?|released|(?:available|hosted)\s+(?:online|at|on)|online)\b"
PUBLIC_CLAIM = re.compile(
    rf"(?<!existing\s)\b{_OURS}\b[^.;:]{{0,40}}?\s(?:is|are|was|were|(?:has|have)\s+been)\s+(?:(?:now|all|also|both|made)\s+)*"
    rf"{_PUBLIC}|\bwe\s+(?:have\s+)?(?:release|publish|open-source)d?\s+(?:our|the|all|both)\b"
    rf"|\bwe\s+(?:have\s+)?ma[kd]e\s+[^.;:]{{0,60}}?\b{_PUBLIC}", re.IGNORECASE)
#: A promise names no place. The paper's checklist makes one, and the ZIP's own text has no reason to.
PUBLIC_PROMISE = re.compile(
    rf"\bwill\s+(?:all\s+)?be\s+(?:made\s+)?{_PUBLIC}|\bwe\s+will\s+(?:release|publish|open-source|make)\b",
    re.IGNORECASE)


def no_identity(z: ZipContents, identity: IdentityTerms) -> Iterator[Finding]:
    pattern, short = identity.pattern(), identity.short_pattern()
    for p in z.passages:
        if pattern.search(p.text) or p.ours and short.search(p.text):
            # The finding does not print the name, so a log of the check stays anonymous.
            yield Finding("identity", f"{p.file}, {p.place}", "holds a name or account that identifies an author")


def nothing_private(z: ZipContents) -> Iterator[Finding]:
    for p in z.passages:
        for kind, pattern in PRIVATE.items():
            if pattern.search(p.text):
                yield Finding(kind, f"{p.file}, {p.place}", f"holds a {kind}")


def paper_words(z: ZipContents) -> Iterator[Finding]:
    """Our own text uses the paper's words. A style sheet has words of its own, such as an alignment's name."""
    for p in _ours(z):
        if not p.file.endswith(".css") or p.place == "file name":
            yield from _matches("words", p, (BANNED_WORDS, OLD_THRESHOLD, DASH))
        yield from _matches("invisible character", p, (INVISIBLE,))


def no_run_dates(z: ZipContents) -> Iterator[Finding]:
    for p in _ours(z):
        yield from _matches("date", p, (RUN_DATE,))


def no_links_or_claims(z: ZipContents) -> Iterator[Finding]:
    """Our own text links nowhere and never says that code or data is public."""
    for p in _ours(z):
        yield from _matches("link", Passage(p.file, p.place, p.text.replace(_NAMESPACE, ""), True), (LINK,))
        yield from _matches("public claim", p, (PUBLIC_CLAIM, PUBLIC_PROMISE))


def _ours(z: ZipContents) -> Iterator[Passage]:
    return (p for p in z.passages if p.ours)


def _matches(rule: str, p: Passage, patterns: tuple[re.Pattern[str], ...]) -> Iterator[Finding]:
    for pattern in patterns:
        if match := pattern.search(p.text):
            line = p.text.count("\n", 0, match.start()) + 1
            yield Finding(rule, f"{p.file}, {p.place}, line {line}", f"holds {match.group()!r}")
