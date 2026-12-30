"""The names that may not appear in the ZIP. We read them at build time and store none in the code."""
from __future__ import annotations

import re
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

#: Values that identify nobody.
_GENERIC = {"anonymous", "anonymous authors", "independent researcher", "localhost", "example.com"}
_PUBLIC_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com",
                "proton.me", "protonmail.com", "example.com"}
#: A shorter single word would hit ordinary text and cited authors, such as a common surname. We look for it as it is
#: written, and only in the text that we wrote ourselves.
_SHORTEST_WORD = 6
_SHORTEST_OWN_WORD = 3
#: Account and machine names that identify nobody.
_COMMON_ACCOUNTS = {"root", "user", "admin", "ubuntu", "runner", "mac", "macbook", "imac"}
#: The part of an address before the @ that names a role. We still look for the whole address and for its domain.
_ROLE_ACCOUNTS = {"research", "contact", "info", "hello", "office", "admin", "mail", "team"}
_COLUMNS = ("name", "email", "affiliation", "openreview")


@dataclass(frozen=True)
class IdentityTerms:
    terms: tuple[str, ...]
    #: Names too short to look for in a model's reply or in a list of references.
    short_terms: tuple[str, ...] = ()

    def pattern(self) -> re.Pattern[str]:
        """Matches a term in any case, with any space, hyphen, dot or underscore between its words."""
        if not self.terms:
            raise ValueError("no name to look for, so the check cannot run")
        parts = ["[\\s\\-_.]*".join(map(re.escape, re.split(r"[\s\-_]+", t.strip("~ ")))) for t in self.terms]
        return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(parts)})(?![A-Za-z0-9])", re.IGNORECASE)

    def short_pattern(self) -> re.Pattern[str]:
        """Matches a short name as a whole word, as it is written. Without any short name it matches nothing."""
        return re.compile(rf"(?<![A-Za-z0-9])(?:{'|'.join(map(re.escape, self.short_terms)) or '(?!)'})(?![A-Za-z0-9])")


def read_identity_terms(authors_file: Path, repositories: tuple[Path, ...]) -> IdentityTerms:
    """Names, accounts and addresses from the authors' file, git, this machine and its home folder."""
    terms = _all_terms(authors_file.read_text(encoding="utf-8"))
    for repo in repositories:
        terms |= {_git(repo, "config", "user.name"), *_email_terms(_git(repo, "config", "user.email"))}
        for url in _git(repo, "config", "--get-regexp", r"remote\..*\.url").splitlines():
            terms |= set(re.split(r"[/:]", url.removesuffix(".git"))[-2:])
    terms |= {Path.home().name, socket.gethostname().split(".")[0]}
    return identity_of(terms)


def identity_of(terms: set[str]) -> IdentityTerms:
    return IdentityTerms(tuple(sorted(filter(_identifies, terms))), tuple(sorted(filter(_is_short_name, terms))))


def identity_of_authors_file(text: str) -> IdentityTerms:
    return identity_of(_all_terms(text))


def _all_terms(text: str) -> set[str]:
    """The table's names, emails, affiliations and accounts, and every quoted name in the text around it."""
    terms: set[str] = set()
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in text.splitlines()
            if line.strip().startswith("|")]
    if not rows or not set(_COLUMNS) <= {c.lower() for c in rows[0]}:
        raise ValueError(f"the authors' file has no table with the columns {_COLUMNS}")
    head = [c.lower() for c in rows[0]]
    for row in rows[2:]:
        cells = dict(zip(head, row, strict=True))
        terms |= {cells["affiliation"], cells["openreview"], *_email_terms(cells["email"]), *_name_terms(cells["name"])}
    prose = " ".join(line for line in text.splitlines() if not line.strip().startswith("|"))
    terms |= set(re.findall(r'"([^"]{4,60})"', prose))
    return terms


def _name_terms(name: str) -> set[str]:
    first, *rest = name.split()
    surname = " ".join(rest)
    return {name, f"{surname}, {first}", surname, *surname.split("-"), first}


def _email_terms(email: str) -> set[str]:
    if "@" not in email:
        return set()
    account, domain = email.split("@", 1)
    own = set() if domain in _PUBLIC_MAIL else {domain, domain.rsplit(".", 1)[0]}
    accounts = set() if account.lower() in _ROLE_ACCOUNTS else {account}
    return {*accounts, *own, *(set() if domain == "example.com" else {email})}


def _identifies(term: str) -> bool:
    words = re.split(r"[\s\-_]+", term.strip("~ "))
    return term.lower() not in _GENERIC and (len(words) > 1 or len(term) >= _SHORTEST_WORD)


def _is_short_name(term: str) -> bool:
    return (_SHORTEST_OWN_WORD <= len(term) < _SHORTEST_WORD and term.isalnum()
            and term.lower() not in _GENERIC | _COMMON_ACCOUNTS)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False).stdout.strip()
