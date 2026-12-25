"""Small checks for form fields (free text and dates), shared by every module."""

from datetime import date

from app.exceptions import RuleError


def clean_text_field(text: str, label: str, *, required: bool, max_length: int = 500) -> str | None:
    """Trim a free-text field and check it is present (if required) and not too long.

    Returns None for an optional field left empty, so the database stores NULL
    rather than an empty string.
    """
    cleaned = text.strip()
    if not cleaned:
        if required:
            raise RuleError(f"{label} is required.")
        return None
    if len(cleaned) > max_length:
        raise RuleError(f"{label} must be {max_length} characters or fewer (it has {len(cleaned)}).")
    return cleaned


def parse_form_date(text: str, label: str) -> date:
    """Read a YYYY-MM-DD date from a form field, with a clear message if it is missing or wrong."""
    if not text.strip():
        raise RuleError(f"Choose a {label} date.")
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise RuleError(f"Enter a valid {label} date.") from None
