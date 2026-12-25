"""Database work for attendance: marking days, HR's day sheet and the monthly calendar."""

import calendar
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta

from app import attendance_rules, config, db
from app.exceptions import RuleError
from app.services import holidays


@dataclass(frozen=True)
class CalendarDay:
    """One square of the monthly calendar."""

    day: date
    kind: str
    in_month: bool
    holiday_name: str | None


def approved_leave(connection: sqlite3.Connection, employee_id: int, start: date, end: date) -> dict[date, str]:
    """Return {date: leave type} for every day from start to end covered by approved leave."""
    rows = connection.execute(
        "SELECT leave_type, start_date, end_date FROM leave_requests"
        " WHERE employee_id = ? AND status = 'approved' AND start_date <= ? AND end_date >= ?",
        (employee_id, end.isoformat(), start.isoformat()),
    ).fetchall()
    covered: dict[date, str] = {}
    for row in rows:
        day = max(date.fromisoformat(row["start_date"]), start)
        last = min(date.fromisoformat(row["end_date"]), end)
        while day <= last:
            covered[day] = row["leave_type"]
            day += timedelta(days=1)
    return covered


def marks_between(connection: sqlite3.Connection, employee_id: int, start: date, end: date) -> dict[date, str]:
    """Return {date: status} for one person's marks from start to end."""
    rows = connection.execute(
        "SELECT work_date, status FROM attendance WHERE employee_id = ? AND work_date BETWEEN ? AND ?",
        (employee_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    return {date.fromisoformat(row["work_date"]): row["status"] for row in rows}


def mark(employee_id: int, day: date, status: str, marker: sqlite3.Row) -> None:
    """Save one person's status for one day, replacing an earlier mark for that day.

    The checks and the save share one transaction, so leave approved at the
    same moment cannot slip in between them.
    """
    today = config.today()
    attendance_rules.check_marker(marker["id"], marker["role"], employee_id, day, today)
    with db.transaction() as connection:
        employee = connection.execute("SELECT name, join_date, is_active FROM employees WHERE id = ?",
                                      (employee_id,)).fetchone()
        if employee is None or not employee["is_active"]:
            raise RuleError("Attendance can only be marked for an active employee.")
        attendance_rules.check_mark(
            status, day, today=today, join_date=date.fromisoformat(employee["join_date"]),
            holiday_name=holidays.between(connection, day, day).get(day),
            leave_type=approved_leave(connection, employee_id, day, day).get(day),
        )
        connection.execute(
            "INSERT INTO attendance (employee_id, work_date, status, marked_by) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (employee_id, work_date) DO UPDATE SET status = excluded.status,"
            " marked_by = excluded.marked_by, marked_at = datetime('now')",
            (employee_id, day.isoformat(), status, marker["id"]),
        )


def mark_many(day: date, statuses: dict[int, str], marker: sqlite3.Row) -> tuple[int, list[str]]:
    """Save HR's day sheet; return how many were saved and a message for each refused row.

    Each row is saved on its own, so one refused row does not lose the others.
    """
    saved, problems = 0, []
    names = {row["id"]: row["name"] for row in db.fetch_all("SELECT id, name FROM employees")}
    for employee_id, status in statuses.items():
        try:
            mark(employee_id, day, status, marker)
            saved += 1
        except RuleError as error:
            problems.append(f"{names.get(employee_id, 'Unknown employee')}: {error}")
    return saved, problems


def _kind_on(connection: sqlite3.Connection, person: sqlite3.Row, day: date,
             holiday_name: str | None) -> tuple[str | None, str]:
    """Return one person's mark (or None) and what the day is for them (one of DAY_KINDS)."""
    current = marks_between(connection, person["id"], day, day).get(day)
    kind = attendance_rules.classify_day(
        day, today=config.today(), join_date=date.fromisoformat(person["join_date"]), mark=current,
        holiday_name=holiday_name, leave_type=approved_leave(connection, person["id"], day, day).get(day))
    return current, kind


def day_sheet(day: date, manager_id: int | None = None) -> list[dict]:
    """List active people who had joined by this day, with what the day is for each.

    With manager_id, only that manager's direct reports are listed (for the dashboard).
    """
    sql = ("SELECT id, name, employee_code, department, join_date FROM employees"
           " WHERE is_active = 1 AND join_date <= ? AND (? IS NULL OR manager_id = ?)"
           " ORDER BY department, name")
    with closing(db.connect()) as connection:
        people = connection.execute(sql, (day.isoformat(), manager_id, manager_id)).fetchall()
        holiday_name = holidays.between(connection, day, day).get(day)
        rows = []
        for person in people:
            current, kind = _kind_on(connection, person, day, holiday_name)
            rows.append({"person": person, "mark": current, "kind": kind})
    return rows


def status_on(employee: sqlite3.Row, day: date) -> str:
    """Return what one day is for one person (one of DAY_KINDS), for their dashboard."""
    with closing(db.connect()) as connection:
        return _kind_on(connection, employee, day, holidays.between(connection, day, day).get(day))[1]


def month_calendar(employee: sqlite3.Row, year: int, month: int) -> list[list[CalendarDay]]:
    """Build the month as weeks (Monday first) of described days, padded with the neighbouring months."""
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    first, last = weeks[0][0], weeks[-1][-1]
    with closing(db.connect()) as connection:
        day_marks = marks_between(connection, employee["id"], first, last)
        leave = approved_leave(connection, employee["id"], first, last)
        holiday_names = holidays.between(connection, first, last)
    today = config.today()
    join_date = date.fromisoformat(employee["join_date"])
    return [
        [CalendarDay(day, attendance_rules.classify_day(day, today=today, join_date=join_date,
                                                        mark=day_marks.get(day),
                                                        holiday_name=holiday_names.get(day),
                                                        leave_type=leave.get(day)),
                     day.month == month, holiday_names.get(day))
         for day in week]
        for week in weeks
    ]
