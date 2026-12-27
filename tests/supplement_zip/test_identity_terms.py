"""The names come from the authors' file, and a common word next to a name is not a name."""
from __future__ import annotations

import pytest
from sample_zip import AUTHORS, identity

from src.supplement_zip.identity_terms import IdentityTerms, terms_of_authors_file


@pytest.mark.parametrize("text", [
    "Quill Fixture-Placeholder", "quill fixture placeholder", "Fixture-\nPlaceholder", "qfixtureplaceholder",
    "~Quill_Fixture1", "io testname", "/data/fixturestudio/x", "placeholder institute of tests"])
def test_a_name_is_found(text):
    assert identity().pattern().search(text)


@pytest.mark.parametrize("text", ["Independent Researcher", "Nowhere", "fixtures", "gmail.com", "io"])
def test_ordinary_text_is_not_a_name(text):
    assert not identity().pattern().search(text)


def test_a_file_without_the_table_is_refused():
    with pytest.raises(ValueError, match="no table"):
        terms_of_authors_file("# Authors\n")
    with pytest.raises(ValueError, match="no name"):
        IdentityTerms(()).pattern()


def test_the_public_mail_domain_is_not_a_name():
    assert "gmail.com" not in terms_of_authors_file(AUTHORS.read_text(encoding="utf-8"))
