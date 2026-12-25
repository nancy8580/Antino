"""Tests for the shared quote check used by policy answers and resume screening."""

import pytest

from app.quotes import clean_quote, normalise_spacing, quote_found

TEXT = "Write advanced SQL daily in PostgreSQL and BigQuery, using window functions and CTEs to build\ncohort tables."


def test_spacing_and_line_breaks_are_collapsed():
    assert normalise_spacing("a  b\n\tc ") == "a b c"


def test_quotation_marks_and_extra_spaces_are_removed():
    assert clean_quote('  \u201cusing window   functions\u201d ') == "using window functions"


@pytest.mark.parametrize("not_text", [None, 42, ["a"], {"q": "a"}])
def test_anything_that_is_not_text_becomes_empty(not_text):
    assert clean_quote(not_text) == ""


def test_quote_across_a_line_break_is_found():
    assert quote_found("CTEs to build cohort tables.", TEXT, min_chars=3)


def test_invented_or_changed_quote_is_not_found():
    assert not quote_found("Write expert SQL daily", TEXT, min_chars=3)


def test_too_short_quote_is_not_accepted():
    assert not quote_found("SQ", TEXT, min_chars=3)
    assert not quote_found("", TEXT, min_chars=1)
