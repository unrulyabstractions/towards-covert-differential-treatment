"""Rules on the page: it works offline, and its data files hold data and no code."""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator

from src.supplement_zip.zip_contents import Finding, ZipContents, is_viewer_data, viewer_value

#: Each of these can leave the machine, or fails on a page opened from a double-click.
_NETWORK = re.compile(
    r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b|\bimportScripts\b|\bimport\s*\("
    r"|\bserviceWorker\b|\bRTCPeerConnection\b|@import\b|<iframe\b|<form\b|<object\b|<embed\b|<base\b"
    r"|\bpreconnect\b|\bprefetch\b|type=[\"']module", re.IGNORECASE)
#: An address with a host, also without its scheme.
_ADDRESS = re.compile(r"(?:src|href|action|srcset|poster)\s*=\s*[\"']?\s*(?:[a-z][a-z0-9+.-]*:)?//"
                      r"|url\(\s*[\"']?\s*(?:[a-z][a-z0-9+.-]*:)?//|[\"'`](?:https?|wss?):|[\"'`]//[a-z0-9]",
                      re.IGNORECASE)
_NAMESPACE = "http://www.w3.org/2000/svg"
_REFERENCE = re.compile(r"<(?:script|link|img|a|source)\b[^>]*?\b(?:src|href)\s*=\s*[\"']([^\"'#][^\"']*)[\"']", re.IGNORECASE)
#: Stored replies are data. Written as markup, a reply could run or hide text.
_MARKUP = re.compile(r"\.(?:innerHTML|outerHTML)\s*\+?=|\binsertAdjacentHTML\b|\bdocument\.write\b|\beval\s*\(|new Function\b")


def page_is_offline(z: ZipContents) -> Iterator[Finding]:
    for name, data in z.files.items():
        if not name.endswith((".html", ".css", ".js")) or is_viewer_data(name):
            continue
        text = data.decode("utf-8", errors="replace").replace(_NAMESPACE, "")
        for pattern, what in ((_NETWORK, "can reach the network"), (_ADDRESS, "holds a network address"),
                              (_MARKUP, "writes text as markup")):
            if match := pattern.search(text):
                yield Finding("offline page", name, f"{what}: {match.group()!r}")
        if name.endswith(".html"):
            for target in _REFERENCE.findall(text):
                path = posixpath.normpath(posixpath.join(posixpath.dirname(name), target.split("#")[0]))
                if path not in z.files:
                    yield Finding("offline page", name, f"points to a file that is not in the ZIP: {target}")


def page_data_is_data(z: ZipContents) -> Iterator[Finding]:
    for name, data in z.files.items():
        if is_viewer_data(name) and viewer_value(data.decode("utf-8", errors="replace")) is None:
            yield Finding("page data", name, "is not one call with one JSON value")
