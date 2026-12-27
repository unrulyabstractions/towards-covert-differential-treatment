"""Rules on the supplement: metadata without a person, a path or a date, and text without a name or a public claim."""
from __future__ import annotations

import re
import subprocess
import tempfile
import zlib
from collections.abc import Iterator
from pathlib import Path

from src.supplement_zip.check_text_rules import BANNED_WORDS, OLD_THRESHOLD, PRIVATE, PUBLIC_CLAIM
from src.supplement_zip.identity_terms import IdentityTerms
from src.supplement_zip.zip_contents import Finding, ZipContents

_EMPTY = rb"(?:\(\s*\)|<\s*>)"
#: The venue wants neither a title nor an author in the metadata. An embedded figure carries metadata of its own.
_METADATA = {
    "an author": re.compile(rb"/Author\s*(?!\s|" + _EMPTY + rb")[(<\d]"),
    "a date": re.compile(rb"/(?:CreationDate|ModDate)\s*(?!\s|" + _EMPTY + rb")[(<\d]"),
    "the path of a source file": re.compile(rb"/PTEX\.FileName\b"),
    "a script": re.compile(rb"/(?:JavaScript|Launch)\b"),
    "an attached file": re.compile(rb"/EmbeddedFiles?\b"),
    "an XMP record": re.compile(rb"<x:xmpmeta|<\?xpacket"),
}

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
            if pattern.search(raw):
                yield Finding("pdf metadata", name, f"holds {what}")
        try:
            info, text = _tool("pdfinfo", data), _tool("pdftotext", data)
        except (OSError, subprocess.CalledProcessError) as error:
            yield Finding("pdf", name, f"cannot be read, so it cannot be checked: {type(error).__name__}")
            continue
        for field in ("Title", "Author"):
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
        for pattern in (BANNED_WORDS, OLD_THRESHOLD):
            yield from _word_notices(name, text, pattern)


def _word_notices(name: str, text: str, pattern: re.Pattern[str]) -> Iterator[Finding]:
    """The supplement prints helper prompts and cited titles word for word, so its words are for a person to judge."""
    pages: dict[str, list[int]] = {}
    for match in pattern.finditer(text):
        pages.setdefault(" ".join(match.group().lower().split()), []).append(_page(text, match.start()))
    for word, found in sorted(pages.items()):
        shown = ", ".join(map(str, sorted(set(found))[:12]))
        yield Finding("words", name, f"{word!r} appears {len(found)} times, on pages {shown}", refuses=False)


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
