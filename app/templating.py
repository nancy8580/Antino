"""The one shared Jinja2 template loader, so every route renders pages the same way."""

from datetime import date
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.leave_rules import format_date
from app.security import ROLE_LABELS

templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")


def nice_date(value: str | date) -> str:
    """Template filter: show a stored YYYY-MM-DD date as 'Thu 24 Dec 2026'."""
    return format_date(date.fromisoformat(value) if isinstance(value, str) else value)


# Available in every template, e.g. {{ role_labels[user.role] }} -> "HR Admin".
templates.env.globals["role_labels"] = ROLE_LABELS
templates.env.filters["nice_date"] = nice_date
