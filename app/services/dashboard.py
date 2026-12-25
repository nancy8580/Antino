"""The numbers on the home dashboard, gathered from the other services for each role."""

import sqlite3
from collections import Counter
from datetime import date

from app import db, leave_service
from app.services import attendance

# HR's attendance summary, in the order shown.
TODAY_KINDS = ("present", "half_day", "absent", "leave", "not_marked")


def personal(user: sqlite3.Row, today: date) -> dict:
    """Everyone's own card: leave balances, today's attendance and their pending requests."""
    return {
        "balances": leave_service.balances(user["id"]),
        "today_kind": attendance.status_on(user, today),
        "pending": [row for row in leave_service.my_requests(user["id"]) if row["status"] == "pending"],
    }


def pending_count(user: sqlite3.Row) -> int:
    """Count the leave requests waiting for this manager or HR admin to decide."""
    return sum(1 for row in leave_service.team_requests(user) if row["status"] == "pending")


def team(user: sqlite3.Row, today: date) -> dict:
    """A manager's card: team size, who is on leave today, and approvals waiting."""
    rows = attendance.day_sheet(today, manager_id=user["id"])
    return {
        "size": db.fetch_one("SELECT COUNT(*) AS n FROM employees WHERE manager_id = ? AND is_active = 1",
                             (user["id"],))["n"],
        "on_leave": [row["person"] for row in rows if row["kind"] == "leave"],
        "pending": pending_count(user),
    }


def company(user: sqlite3.Row, today: date) -> dict:
    """HR's card: headcount, today's attendance for everyone, and approvals waiting.

    On a weekend or holiday most people show as that instead of "not marked",
    so the page says what kind of day it is.
    """
    kinds = Counter(row["kind"] for row in attendance.day_sheet(today))
    return {
        "headcount": db.fetch_one("SELECT COUNT(*) AS n FROM employees WHERE is_active = 1")["n"],
        "today": {kind: kinds[kind] for kind in TODAY_KINDS},
        "day_off": kinds["holiday"] + kinds["weekend"],
        "pending": pending_count(user),
    }
