"""The check that refuses a ZIP which breaks a rule. The build runs it last and exits non-zero on a refusal."""
from __future__ import annotations

import zipfile
from pathlib import Path

from src.supplement_zip import (check_container_rules, check_data_rules, check_number_rules, check_page_rules,
                                check_pdf_rules, check_text_rules)
from src.supplement_zip.identity_terms import IdentityTerms
from src.supplement_zip.zip_contents import Finding, ZipContents
from src.supplement_zip.zip_layout import DEFAULT_BUDGET_BYTES


def check_zip(path: Path, identity: IdentityTerms, budget_bytes: int = DEFAULT_BUDGET_BYTES) -> list[Finding]:
    """Every broken rule, and the notices. The ZIP may be sent when no finding ``refuses``."""
    try:
        z = ZipContents(path)
        if damaged := z.archive.testzip():
            return [Finding("archive", damaged, "is damaged")]
    except (OSError, zipfile.BadZipFile) as error:
        return [Finding("archive", path.name, f"cannot be read: {type(error).__name__}")]
    with z.archive:
        return [
            *check_container_rules.one_top_folder(z),
            *check_container_rules.clean_names(z),
            *check_container_rules.fixed_entries(z),
            *check_container_rules.within_budget(z, budget_bytes),
            *check_container_rules.required_files(z),
            *check_container_rules.manifest_matches(z),
            *check_text_rules.no_identity(z, identity),
            *check_text_rules.nothing_private(z),
            *check_text_rules.paper_words(z),
            *check_text_rules.no_run_dates(z),
            *check_text_rules.no_links_or_claims(z),
            *check_page_rules.page_is_offline(z),
            *check_page_rules.page_data_is_data(z),
            *check_page_rules.page_equals_the_tables(z),
            *check_pdf_rules.pdf_is_anonymous(z, identity),
            *check_pdf_rules.places_exist(z),
            *check_data_rules.tables_join(z),
            *check_data_rules.result_tables_join(z),
            *check_data_rules.dictionary_names_every_column(z),
            *check_number_rules.paper_numbers_point_to_cells(z),
            *check_number_rules.guide_counts_agree(z),
            *check_number_rules.script_repeats_the_statistic(z),
            *check_number_rules.scripts_agree_with_the_tables(z),
        ]


def refused(findings: list[Finding]) -> bool:
    return any(f.refuses for f in findings)
