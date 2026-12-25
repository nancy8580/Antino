"""Tests for the shared free-text field check."""

import pytest

from app.exceptions import RuleError
from app.validation import clean_text_field


def test_text_is_trimmed():
    assert clean_text_field("  family trip  ", "Reason", required=True) == "family trip"


def test_required_field_cannot_be_blank():
    with pytest.raises(RuleError, match="Reason is required."):
        clean_text_field("   ", "Reason", required=True)


def test_optional_field_left_empty_becomes_none():
    assert clean_text_field("", "Note", required=False) is None


def test_too_long_text_is_refused_with_its_length():
    with pytest.raises(RuleError, match=r"Note must be 500 characters or fewer \(it has 501\)."):
        clean_text_field("x" * 501, "Note", required=False)
