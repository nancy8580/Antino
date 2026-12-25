"""Database queries about company holidays, shared by leave and attendance."""

import sqlite3
from datetime import date

from app import db


def between(connection: sqlite3.Connection, start: date, end: date) -> dict[date, str]:
    """Return the holidays from start to end (inclusive) as {date: name}.

    ISO dates sort correctly as text, so BETWEEN works on them.
    """
    rows = connection.execute(
        "SELECT holiday_date, name FROM holidays WHERE holiday_date BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    return {date.fromisoformat(row["holiday_date"]): row["name"] for row in rows}


def in_year(year: int) -> list[sqlite3.Row]:
    """Return one year's holidays in date order, for the holiday list on the leave page."""
    return db.fetch_all(
        "SELECT holiday_date, name FROM holidays WHERE holiday_date BETWEEN ? AND ? ORDER BY holiday_date",
        (f"{year}-01-01", f"{year}-12-31"),
    )
