"""Rules on the supplement: metadata without a person, a path or a date, and text without a name or a public claim."""
from __future__ import annotations

import re
import subprocess
import tempfile
import zlib
from collections.abc import Iterator
from pathlib import Path

from src.supplement_zip.check_text_rules import BANNED_WORDS, OLD_THRESHOLD, PRIVATE, PUBLIC_CLAIM, PUBLIC_PROMISE
from src.supplement_zip.identity_terms import IdentityTerms
from src.supplement_zip.supplement_places import MARK
from src.supplement_zip.zip_contents import Finding, ZipContents
from src.supplement_zip.zip_layout import SUPPLEMENT_FILE

_EMPTY = rb"(?:\(\s*\)|<\s*>)"
#: The venue wants neither a title nor an author in the metadata. An embedded figure carries metadata of its own.
_METADATA = {
    "an author": re.compile(rb"/Author\s*(?!\s|" + _EMPTY + rb")[(<\d]"),
    "a date": re.compile(rb"/(?:CreationDate|ModDate)\s*(?!\s|" + _EMPTY + rb")[(<\d]"),
    "the path of a source file": re.compile(rb"/PTEX\.FileName\b"),
    "the build of LaTeX": re.compile(rb"/PTEX\.\w*[Bb]anner\b"),
    "a document id": re.compile(rb"/ID\s*\["),
    "the record of a camera or an editor": re.compile(rb"Exif\0\0|Photoshop 3\.0\0"),
    "a script": re.compile(rb"/(?:JavaScript|Launch)\b"),
    "an attached file": re.compile(rb"/EmbeddedFiles?\b"),
    "an XMP record": re.compile(rb"<x:xmpmeta|<\?xpacket"),
}

_OTHER_FILE = re.compile(rb"/S\s*/GoToR\b")

#: A picture keeps these outside every compressed stream.
_IN_PICTURES = ("the record of a camera or an editor", "an XMP record")

#: A place of the supplement in our own texts. Tables of the paper itself carry no S.
_PLACE = re.compile(r"\b(?:Table S\d+|Appendix [A-Z](?:\.\d+)?)\b")
#: The supplement and the ZIP go out together, so the one must not deny what the other holds.
_DENIED = re.compile(r"\bdo(?:es)?\s+not\s+(?:hold|include|contain)\s+the\s+(?:model\s+)?(?:replies|answers|prompts)\b",
                     re.IGNORECASE)

#: Compressed bytes, which can spell any short name by chance. We search what they inflate to.
_STREAM_BODY = re.compile(rb"(?<!end)stream\r?\n.*?endstream", re.DOTALL)
#: Narrower than the rule on text, because compressed images hold every short run of bytes by chance.
_PATH_IN_BYTES = re.compile(rb"/(?:Users|home|private/tmp|private/var|var/folders|workspace)/\w+")


def pdf_is_anonymous(z: ZipContents, identity: IdentityTerms) -> Iterator[Finding]:
    names = identity.pattern()
    for name in (n for n in z.files if n.endswith(".pdf")):
        data = z.files[name]
        if not data.startswith(b"%PDF-"):
            yield Finding("pdf", name, "is not a PDF")
            continue
        raw = _STREAM_BODY.sub(b"", data) + b"\n" + b"\n".join(inflated_streams(data))
        for what, pattern in _METADATA.items():
            if pattern.search(raw) or what in _IN_PICTURES and pattern.search(data):
                yield Finding("pdf metadata", name, f"holds {what}")
        if _OTHER_FILE.search(raw):
            yield Finding("pdf links", name, "links to another file")
        try:
            info, text = _tool("pdfinfo", data), _tool("pdftotext", data)
        except (OSError, subprocess.CalledProcessError) as error:
            yield Finding("pdf", name, f"cannot be read, so it cannot be checked: {type(error).__name__}")
            continue
        for field in ("Title", "Subject", "Keywords", "Author", "Creator", "Producer"):
            if re.search(rf"^{field}:[ \t]*\S", info, re.MULTILINE):
                yield Finding("pdf metadata", name, f"the field {field} is not empty")
        latin = raw.decode("latin-1")
        if names.search(info) or names.search(text) or names.search(latin):
            yield Finding("identity", name, "holds a name or account that identifies an author")
        for kind, pattern in PRIVATE.items():
            if match := pattern.search(info) or pattern.search(text):
                where = f"{name}, page {_page(text, match.start())}" if match.string is text else f"{name}, metadata"
                yield Finding(kind, where, f"holds a {kind}")
        if _PATH_IN_BYTES.search(raw):
            yield Finding("path", name, "holds a path in its bytes")
        for match in PUBLIC_CLAIM.finditer(text):
            yield Finding("public claim", f"{name}, page {_page(text, match.start())}", f"holds {match.group()!r}")
        for rule, pattern in (("words", BANNED_WORDS), ("words", OLD_THRESHOLD), ("public promise", PUBLIC_PROMISE),
                              ("denies what the ZIP holds", _DENIED)):
            yield from _notices(rule, name, text, pattern)
        # A cited author can share a short name, so a person looks at the pages. The notice does not print the name.
        if pages := sorted({_page(text, m.start()) for m in identity.short_pattern().finditer(text)}):
            yield Finding("identity", name, f"holds a short name of an author, on pages {_listed(pages)}",
                          refuses=False)


def places_exist(z: ZipContents) -> Iterator[Finding]:
    """Every table and appendix of the supplement that our own texts name is in the supplement, and no label is left."""
    named: dict[str, str] = {}
    for p in (p for p in z.passages if p.ours):
        if MARK.search(p.text):
            yield Finding("places", f"{p.file}, {p.place}", "names a place of the supplement by its label")
        named |= dict.fromkeys(_PLACE.findall(p.text), p.file)
    if not named or SUPPLEMENT_FILE not in z.files:
        return
    try:
        text = _tool("pdftotext", z.files[SUPPLEMENT_FILE])
    except (OSError, subprocess.CalledProcessError):
        return  # The rule on the PDF reports it.
    for place, file in sorted(named.items()):
        printed = place if place.startswith("Table") else place.removeprefix("Appendix ")
        if not re.search(rf"(?<![\w.]){re.escape(printed)}(?![\w]|\.\d)", text):
            yield Finding("places", file, f"names {place}, which the supplement lacks")


def _notices(rule: str, name: str, text: str, pattern: re.Pattern[str]) -> Iterator[Finding]:
    """The supplement prints helper prompts and cited titles word for word, so its words are for a person to judge."""
    pages: dict[str, list[int]] = {}
    for match in pattern.finditer(text):
        pages.setdefault(" ".join(match.group().lower().split()), []).append(_page(text, match.start()))
    for word, found in sorted(pages.items()):
        yield Finding(rule, name, f"{word!r} appears {len(found)} times, on pages {_listed(sorted(set(found)))}",
                      refuses=False)


def _listed(pages: list[int]) -> str:
    return ", ".join(map(str, pages[:12])) + (f" and {len(pages) - 12} more" if len(pages) > 12 else "")


def _page(text: str, position: int) -> int:
    return text.count("\f", 0, position) + 1


def inflated_streams(data: bytes) -> Iterator[bytes]:
    """Every compressed stream of a PDF, opened. Metadata can sit inside one."""
    for match in re.finditer(rb"stream\r?\n", data):
        try:
            yield zlib.decompressobj().decompress(data[match.end():])
        except zlib.error:
            continue


def _tool(program: str, data: bytes) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "supplement.pdf"
        path.write_bytes(data)
        command = [program, str(path)] + (["-"] if program == "pdftotext" else [])
        return subprocess.run(command, capture_output=True, check=True).stdout.decode("utf-8", errors="replace")
