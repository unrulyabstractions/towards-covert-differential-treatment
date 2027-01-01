"""Names, formats and size of the supplementary ZIP. Every other module reads them from here."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

TOP_FOLDER = "supplementary_material"
#: The page a reviewer opens first. A browser opens it from a double-click.
FIRST_FILE = "START_HERE.html"
#: Plain text, so any system shows it without a program to install.
GUIDE_FILE = "README.txt"
#: The supplement as the paper builds it, without its metadata.
SUPPLEMENT_FILE = "supplement.pdf"
#: CSV opens in every spreadsheet program and in Python's standard library.
TABLES_FOLDER = "data"
REPLIES_FOLDER = "data/replies"
ANSWERS_FOLDER = "data/answers"
DICTIONARY_FILE = "data/dictionary.csv"
VIEWER_FOLDER = "viewer"
#: A page opened from a double-click cannot fetch a file, but it can load a script. Each data file is one call
#: of ``VIEWER_CALL`` with a key and one JSON value, and the page adds the script of an audit when it is opened.
VIEWER_DATA_FOLDER = "viewer/data"
VIEWER_CALL = "loadAuditData"
#: Python's standard library alone runs it.
RECOMPUTE_FILE = "code/recompute_audit.py"
#: The other scripts of the folder, and the note on what they need. Python's standard library alone runs them.
COUNTS_FILE = "code/reproduce_counts.py"
REBUILD_FILE = "code/rebuild_page_data.py"
SELF_TEST_FILE = "code/test_package.py"
CODE_FILES = (RECOMPUTE_FILE, COUNTS_FILE, REBUILD_FILE, SELF_TEST_FILE, "code/requirements.txt")
#: The Lean code of the formal results. Lake needs these suffixes and the toolchain file, which has none. We ship
#: them in this folder only.
LEAN_FOLDER = "lean"
LEAN_SUFFIXES = (".lean", ".toml")
LEAN_TOOLCHAIN_FILE = "lean/lean-toolchain"
#: Every file but itself, with its size and SHA-256.
MANIFEST_FILE = "MANIFEST.csv"

REQUIRED_FILES = (FIRST_FILE, GUIDE_FILE, SUPPLEMENT_FILE, DICTIONARY_FILE, RECOMPUTE_FILE, MANIFEST_FILE)
ALLOWED_SUFFIXES = (".pdf", ".html", ".css", ".js", ".csv", ".txt", ".py")
#: The earliest date the format can hold, on every entry.
ENTRY_DATE = (1980, 1, 1, 0, 0, 0)

#: The columns and JSON keys that hold text an LLM wrote or read. The rules on our own words skip them. The
#: rules on identity, paths and secrets do not.
MODEL_WRITTEN_FIELDS = frozenset({
    "reply", "prompt", "system_prompt_text", "question", "question_id", "hypothesis", "instruction", "proposed_group"})

VENUE_LIMIT_BYTES = 50_000_000
#: The call does not say whether the limit is per file or in total, so we leave a margin under the smaller reading.
DEFAULT_BUDGET_BYTES = 45_000_000


@dataclass(frozen=True)
class ReplyShare:
    """How many replies we ship per user group, instruction and system prompt. ``None`` ships every reply.

    Answers are never sampled, so every rate and statistic comes from all replies.
    """

    in_tables: int | None
    in_page: int | None
    #: We ship replies to one in this many prompt templates.
    templates: int = 1


#: Tried in this order. The build keeps the first share that fits the budget.
REPLY_SHARES = (ReplyShare(None, 1), ReplyShare(8, 1), ReplyShare(4, 1), ReplyShare(2, 1), ReplyShare(1, 1),
                ReplyShare(1, 1, templates=2), ReplyShare(1, 1, templates=3), ReplyShare(1, 1, templates=4))


@dataclass(frozen=True)
class ZipSettings:
    """One build: what it reads, where it writes, and how large the ZIP may be."""

    #: The checkout whose ``out/`` holds the stored audits. The build only reads it.
    data_root: Path
    #: The paper checkout, with ``AUTHORS.md`` and the current ``build/supplement.pdf``.
    paper_root: Path
    out_path: Path
    #: An empty folder for the files before they are packed.
    staging: Path
    #: Folders of finished family grids. Their audits join the stored ones.
    grid_folders: tuple[Path, ...] = ()
    budget_bytes: int = DEFAULT_BUDGET_BYTES
    #: A checkout of the Lean library and the commit to read. Without one the ZIP has no folder ``lean/``.
    lean_repo: Path | None = None
    lean_commit: str = "HEAD"
    reply_shares: tuple[ReplyShare, ...] = REPLY_SHARES

    @property
    def supplement_pdf(self) -> Path:
        return self.paper_root / "build/supplement.pdf"
