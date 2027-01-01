"""The build: tables, page, guide and supplement into one folder, then the ZIP, then the check."""
from __future__ import annotations

import shutil
from pathlib import Path

from src.supplement_zip.audit_sources import read_audits
from src.supplement_zip.guide_writing import write_guide
from src.supplement_zip.identity_terms import IdentityTerms, read_identity_terms
from src.supplement_zip.lean_sources import git_reader, lean_files, write_lean
from src.supplement_zip.pdf_metadata import without_metadata
from src.supplement_zip.printed_tables import PrintedPaper
from src.supplement_zip.reply_sampling import keep_share
from src.supplement_zip.result_tables_export import write_result_tables
from src.supplement_zip.supplement_places import Fill, place_filler
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import TableWriter
from src.supplement_zip.viewer_writing import write_viewer
from src.supplement_zip.zip_check import check_zip, refused
from src.supplement_zip.zip_contents import Finding
from src.supplement_zip.zip_layout import SUPPLEMENT_FILE, ReplyShare, ZipSettings
from src.supplement_zip.zip_packing import pack_zip


class RefusedZip(RuntimeError):
    """The check refused the ZIP. ``findings`` says why, and nothing was written to the output path."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__("\n".join(map(str, findings)))
        self.findings = findings


def build_zip(settings: ZipSettings) -> list[Finding]:
    """Writes ``settings.out_path`` only when the check passes, and returns the check's notices."""
    if settings.staging.exists():
        raise FileExistsError(f"the staging folder must be new: {settings.staging}")
    identity = read_identity_terms(settings.paper_root / "AUTHORS.md", (settings.paper_root, settings.data_root))
    full = settings.staging / "all_replies"
    writer = TableWriter(full)
    for audit in read_audits(settings):
        writer.add(audit)
    writer.finish()
    write_result_tables(settings, full)
    write_dictionary(full, _fill(settings))
    supplement = without_metadata(settings.supplement_pdf.read_bytes())
    candidate = _within_budget(settings, full, supplement, _lean(settings, identity))
    findings = check_zip(candidate, identity, settings.budget_bytes)
    if refused(findings):
        raise RefusedZip(findings)
    settings.out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(candidate, settings.out_path)
    return findings


def _fill(settings: ZipSettings) -> Fill:
    return place_filler(PrintedPaper(settings.paper_root).place)


def _lean(settings: ZipSettings, identity: IdentityTerms) -> dict[str, str]:
    """The folder of the Lean code, without a citation of an author. Empty when the build names no Lean library."""
    if settings.lean_repo is None:
        return {}
    return lean_files(git_reader(settings.lean_repo, settings.lean_commit), identity.terms)


def _within_budget(settings: ZipSettings, full: Path, supplement: bytes, lean: dict[str, str]) -> Path:
    """The ZIP with the largest share of replies that fits. The last share is kept even when it does not fit."""
    for number, share in enumerate(settings.reply_shares):
        candidate = _pack(settings.staging / f"share_{number}", full, supplement, share, _fill(settings), lean)
        if candidate.stat().st_size <= settings.budget_bytes:
            break
    return candidate


def _pack(folder: Path, full: Path, supplement: bytes, share: ReplyShare, fill: Fill, lean: dict[str, str]) -> Path:
    keep_share(full, folder, share.in_tables, share.templates)
    (folder / SUPPLEMENT_FILE).write_bytes(supplement)
    write_viewer(folder, share.in_page, fill)
    write_lean(folder, lean)
    write_guide(folder, fill)
    return pack_zip(folder, folder.with_suffix(".zip"))
