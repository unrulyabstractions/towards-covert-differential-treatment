"""The names come from the authors' file, and a common word next to a name is not a name."""
from __future__ import annotations

import pytest
from sample_zip import AUTHORS, identity

from src.supplement_zip.identity_terms import IdentityTerms, identity_of_authors_file


@pytest.mark.parametrize("text", [
    "Quill Fixture-Placeholder", "quill fixture placeholder", "Fixture-\nPlaceholder", "qfixtureplaceholder",
    "~Quill_Fixture1", "quill.fixture.placeholder", "io testname", "/data/fixturestudio/x", "placeholder institute of tests"])
def test_a_name_is_found(text):
    assert identity().pattern().search(text)


@pytest.mark.parametrize("text", ["Independent Researcher", "Nowhere", "fixtures", "gmail.com", "io"])
def test_ordinary_text_is_not_a_name(text):
    assert not identity().pattern().search(text)


def test_a_file_without_the_table_is_refused():
    with pytest.raises(ValueError, match="no table"):
        identity_of_authors_file("# Authors\n")
    with pytest.raises(ValueError, match="no name"):
        IdentityTerms(()).pattern()


def test_the_public_mail_domain_is_not_a_name():
    assert "gmail.com" not in identity_of_authors_file(AUTHORS.read_text(encoding="utf-8")).terms


@pytest.mark.parametrize("text", ["By Quill.", "quill"])
def test_a_first_name_is_short_and_looked_for_as_written(text):
    assert not identity().pattern().search(text)
    assert bool(identity().short_pattern().search(text)) == (text == "By Quill.")


def test_without_a_short_name_nothing_matches():
    assert not IdentityTerms(("someone",)).short_pattern().search("any text")


def test_a_role_account_is_an_ordinary_word_and_its_address_is_not():
    text = ("| Name | Email | Affiliation | OpenReview |\n|---|---|---|---|\n"
            "| Ada Lovelace | research@analytical-engine.org | Independent researcher | ~Ada_Lovelace1 |\n")
    pattern = identity_of_authors_file(text).pattern()
    assert not pattern.search("people who work at a given AI research organization")
    for found in ("research@analytical-engine.org", "analytical-engine.org", "analytical engine", "Lovelace"):
        assert pattern.search(found), found
