"""Removes the metadata of the supplement PDF and of its embedded figures, and leaves its pages as they are.

It also removes the links to other files, such as the paper's own PDF, which the ZIP does not hold. Their text stays.

A PDF is a list of numbered objects and a table that says where each one lies. We keep every object that the table
lists, cut the entries that hold metadata, and write a new table without the document's information and id. A page's
drawing commands are copied byte for byte. We read what LaTeX writes, and refuse an encrypted PDF or one that another
program edited afterwards.
"""
from __future__ import annotations

import re
import zlib
from collections.abc import Iterator
from dataclasses import dataclass

_SPACE = re.compile(rb"(?:[\0\t\n\f\r ]|%[^\r\n]*)*")
_REFERENCE = re.compile(rb"(\d+)\s+(\d+)\s+R(?![A-Za-z])")
_WORD = re.compile(rb"/?[^\0\t\n\f\r ()<>\[\]{}/%]*")
_OBJECT = re.compile(rb"\s*(\d+)\s+(\d+)\s+obj\b")
_STREAM = re.compile(rb"\s*stream\r?\n")

#: Entries that describe a file and draw nothing. ``/Title`` is not here, because a bookmark needs its own.
_METADATA_KEY = re.compile(rb"/(?:PTEX\..*|Metadata|PieceInfo|LastModified|CreationDate|ModDate|Author)", re.DOTALL)
#: Entries whose object is metadata as a whole, so we empty the object too.
#: What a click on a link to another file does.
_OTHER_FILE = re.compile(rb"<<.*?/S\s*/GoToR\b.*>>", re.DOTALL)
_POINTS_TO_METADATA = (b"/PTEX.InfoDict", b"/Metadata")
_HEADER = b"%PDF-1.7\n%\xd0\xd4\xc5\xd8\n"


class UnreadablePdf(ValueError):
    """The PDF has a structure that LaTeX does not write, so we do not guess."""


@dataclass(frozen=True)
class _Place:
    """Where an object lies: at ``position`` in the file, or as number ``position`` of the object stream ``holder``."""

    position: int
    holder: int | None = None


def without_metadata(pdf: bytes) -> bytes:
    """The same pages, with no title, author, date, source path or build id. The same input gives the same bytes."""
    if pdf.count(b"startxref") != 1:
        raise UnreadablePdf("the PDF has no table of objects, or several")
    places, trailer = _read_table(pdf)
    if b"/Encrypt" in trailer:
        raise UnreadablePdf("the PDF is encrypted")
    metadata = {_number(trailer[b"/Info"])} if b"/Info" in trailer else set()
    direct = {n: _object_at(pdf, n, p.position, places) for n, p in places.items() if p.holder is None}
    held = {n: _held_objects(*direct[n]) for n in {p.holder for p in places.values() if p.holder is not None}}
    for body, _ in direct.values():
        metadata |= _metadata_objects(body)
    for objects in held.values():
        for body in objects.values():
            metadata |= _metadata_objects(body)

    out, table = bytearray(_HEADER), {0: (0, 0, 255)}
    for number, (body, stream) in sorted(direct.items()):
        if b"/XRef" == _entries(body).get(b"/Type"):
            continue
        table[number] = (1, len(out), 0)
        if number in held:
            kept = {n: _cleaned(b, n in metadata) for n, b in held[number].items()}
            table.update({n: (2, number, index) for index, n in enumerate(kept)})
            body, stream = _object_stream(kept)
        elif number in metadata:
            body, stream = b"<< >>", None
        out += _written(number, _cleaned(body), stream)
    root = trailer[b"/Root"]
    return bytes(out + _table_object(table, root, len(out)))


# --- Values. A value is a name, a number, a string, a reference, a list or a dictionary.

def _skip(data: bytes, at: int) -> int:
    return _SPACE.match(data, at).end()


def _value_end(data: bytes, at: int, cuts: list[tuple[int, int]] | None = None) -> int:
    """The end of the value at ``at``. ``cuts`` collects the spans of the entries that we remove."""
    if data.startswith(b"<<", at):
        for key, start, value, end in _dictionary(data, at, cuts):
            if key and cuts is not None and (
                    _METADATA_KEY.fullmatch(key) or key == b"/A" and _OTHER_FILE.fullmatch(data, value, end)):
                cuts.append((start, end))
        return end
    if data.startswith(b"[", at):
        at = _skip(data, at + 1)
        while not data.startswith(b"]", at):
            at = _skip(data, _value_end(data, at, cuts))
        return at + 1
    if data.startswith(b"(", at):
        return _string_end(data, at)
    if data.startswith(b"<", at):
        return data.index(b">", at) + 1
    match = _REFERENCE.match(data, at) or _WORD.match(data, at)
    if match.end() == at:
        raise UnreadablePdf(f"no value at byte {at}")
    return match.end()


def _dictionary(data: bytes, at: int,
                cuts: list[tuple[int, int]] | None = None) -> Iterator[tuple[bytes, int, int, int]]:
    """(key, its start, its value's start, its value's end) of every entry, then an empty key at the closing mark."""
    at = _skip(data, at + 2)
    while not data.startswith(b">>", at):
        key_end = _WORD.match(data, at).end()
        if not data.startswith(b"/", at):
            raise UnreadablePdf(f"no key at byte {at}")
        value = _skip(data, key_end)
        end = _value_end(data, value, cuts)
        yield data[at:key_end], at, value, end
        at = _skip(data, end)
    yield b"", at, at, at + 2


def _string_end(data: bytes, at: int) -> int:
    depth = 0
    for mark in re.compile(rb"\\.|[()]", re.DOTALL).finditer(data, at):
        depth += {b"(": 1, b")": -1}.get(mark[0], 0)
        if depth == 0:
            return mark.end()
    raise UnreadablePdf("a string has no end")


def _entries(body: bytes) -> dict[bytes, bytes]:
    if not body.startswith(b"<<"):
        return {}
    return {key: body[value:end] for key, _, value, end in _dictionary(body, 0) if key}


def _number(reference: bytes) -> int:
    match = _REFERENCE.fullmatch(reference)
    if not match:
        raise UnreadablePdf("expected a reference to an object")
    return int(match[1])


def _cleaned(body: bytes, is_metadata: bool = False) -> bytes:
    if is_metadata:
        return b"<< >>"
    cuts: list[tuple[int, int]] = []
    _value_end(body, 0, cuts)
    # An entry inside a cut entry goes with it.
    for start, end in sorted((c for c in cuts if not any(o[0] < c[0] and c[1] <= o[1] for o in cuts)), reverse=True):
        body = body[:start] + body[end:]
    return body


def _metadata_objects(body: bytes) -> set[int]:
    """The objects that a metadata entry of ``body`` points to."""
    cuts: list[tuple[int, int]] = []
    _value_end(body, 0, cuts)
    found = set()
    for start, end in cuts:
        key, value = _WORD.match(body, start), body[start:end]
        if key[0] in _POINTS_TO_METADATA and (reference := _REFERENCE.search(value)):
            found.add(int(reference[1]))
    return found


# --- Objects

def _object_at(pdf: bytes, number: int, at: int, places: dict[int, _Place]) -> tuple[bytes, bytes | None]:
    """(value, stream or ``None``) of the object at byte ``at``."""
    head = _OBJECT.match(pdf, at)
    if not head or int(head[1]) != number:
        raise UnreadablePdf(f"object {number} is not where the table says")
    start = _skip(pdf, head.end())
    end = _value_end(pdf, start)
    body, stream = pdf[start:end], _STREAM.match(pdf, end)
    if not stream:
        return body, None
    length = _entries(body)[b"/Length"]
    if _REFERENCE.fullmatch(length):
        place = places[_number(length)]
        if place.holder is not None:
            raise UnreadablePdf("the length of a stream lies in another stream")
        length = _object_at(pdf, _number(length), place.position, places)[0]
    data = pdf[stream.end():stream.end() + int(length)]
    if not re.match(rb"\s*endstream\b", pdf[stream.end() + int(length):][:20]):
        raise UnreadablePdf(f"the stream of object {number} has another length than it says")
    return body, data


def _held_objects(body: bytes, stream: bytes | None) -> dict[int, bytes]:
    """{number: value} of the objects inside an object stream, in order."""
    entries = _entries(body)
    if stream is None or entries.get(b"/Type") != b"/ObjStm" or b"/Extends" in entries:
        raise UnreadablePdf("an object lies in a stream that holds no objects")
    data, first = _inflated(entries, stream), int(entries[b"/First"])
    numbers = [int(n) for n in data[:first].split()]
    out = {}
    for number, offset in zip(numbers[::2], numbers[1::2], strict=True):
        start = _skip(data, first + offset)
        out[number] = data[start:_value_end(data, start)]
    return out


def _inflated(entries: dict[bytes, bytes], stream: bytes) -> bytes:
    if entries.get(b"/Filter") not in (None, b"/FlateDecode") or b"/DecodeParms" in entries:
        raise UnreadablePdf("a stream uses a compression that we do not read")
    return zlib.decompress(stream) if b"/Filter" in entries else stream


def _object_stream(objects: dict[int, bytes]) -> tuple[bytes, bytes]:
    index, data = [], bytearray()
    for number, body in objects.items():
        index.append(b"%d %d" % (number, len(data)))
        data += body + b"\n"
    head = b" ".join(index) + b"\n"
    stream = zlib.compress(head + data, 9)
    return (b"<< /Type /ObjStm /N %d /First %d /Length %d /Filter /FlateDecode >>"
            % (len(objects), len(head), len(stream))), stream


def _written(number: int, body: bytes, stream: bytes | None) -> bytes:
    data = b"" if stream is None else b"\nstream\n" + stream + b"\nendstream"
    return b"%d 0 obj\n" % number + body + data + b"\nendobj\n"


# --- The table of objects

def _read_table(pdf: bytes) -> tuple[dict[int, _Place], dict[bytes, bytes]]:
    at = int(re.search(rb"startxref\s+(\d+)", pdf)[1])
    if pdf.startswith(b"xref", at):
        places, trailer = _plain_table(pdf, at)
    else:
        places, trailer = _stream_table(pdf, at)
    if b"/Prev" in trailer or b"/XRefStm" in trailer:
        raise UnreadablePdf("another program edited the PDF after it was built")
    return places, trailer


def _plain_table(pdf: bytes, at: int) -> tuple[dict[int, _Place], dict[bytes, bytes]]:
    end = pdf.index(b"trailer", at)
    words, places = iter(pdf[at + 4:end].split()), {}
    for first in words:
        for number in range(int(first), int(first) + int(next(words))):
            position, _, kind = int(next(words)), next(words), next(words)
            if kind == b"n":
                places[number] = _Place(position)
    return places, _entries(pdf[_skip(pdf, end + 7):])


def _stream_table(pdf: bytes, at: int) -> tuple[dict[int, _Place], dict[bytes, bytes]]:
    head = _OBJECT.match(pdf, at)
    if not head:
        raise UnreadablePdf("the table of objects is not where the PDF says")
    body, stream = _object_at(pdf, int(head[1]), at, {})
    entries = _entries(body)
    data = _inflated(entries, stream or b"")
    widths = [int(w) for w in entries[b"/W"].strip(b"[] ").split()]
    ranges = [int(n) for n in entries.get(b"/Index", b"[0 %s]" % entries[b"/Size"]).strip(b"[] ").split()]
    places, cursor = {}, 0
    for first, count in zip(ranges[::2], ranges[1::2], strict=True):
        for number in range(first, first + count):
            row = []
            for width in widths:
                row.append(int.from_bytes(data[cursor:cursor + width]))
                cursor += width
            kind = row[0] if widths[0] else 1
            if kind == 1:
                places[number] = _Place(row[1])
            elif kind == 2:
                places[number] = _Place(row[2], holder=row[1])
    return places, entries


def _table_object(table: dict[int, tuple[int, int, int]], root: bytes, at: int) -> bytes:
    """The table as the last object. A number without an object is marked as free."""
    number = max(table) + 1
    table = {**table, number: (1, at, 0)}
    rows = b"".join(kind.to_bytes(1) + place.to_bytes(4) + index.to_bytes(2)
                    for kind, place, index in (table.get(n, (0, 0, 255)) for n in range(number + 1)))
    stream = zlib.compress(rows, 9)
    body = (b"<< /Type /XRef /Size %d /W [1 4 2] /Root %s /Length %d /Filter /FlateDecode >>"
            % (number + 1, root, len(stream)))
    return _written(number, body, stream) + b"startxref\n%d\n%%%%EOF\n" % at
