"""Leave: apply, approve, reject, cancel, balances and the lists the pages show.

All database work for leave lives here; every rule comes from leave_rules.
Balances are worked out from the requests each time and never stored, so a
stored total can never drift out of step with the requests.
"""

import sqlite3
from contextlib import closing
from datetime import date

from app import config, db, leave_rules
from app.validation import clean_text_field
from app.leave_rules import ACTIVE_STATUSES, LEAVE_TYPES, Balance, NotAllowed


def _load_employee(connection: sqlite3.Connection, employee_id: int) -> sqlite3.Row:
    """Fetch the fields the leave rules need about a person."""
    employee = connection.execute("SELECT id, join_date, manager_id FROM employees WHERE id = ?",
                                  (employee_id,)).fetchone()
    if employee is None:
        raise NotAllowed("Employee not found.")
    return employee


def _active_requests(connection: sqlite3.Connection, employee_id: int) -> list[sqlite3.Row]:
    """Fetch the person's pending and approved requests: the ones that use balance."""
    return connection.execute(
        "SELECT leave_type, start_date, end_date, days, status FROM leave_requests"
        " WHERE employee_id = ? AND status IN (?, ?)",
        (employee_id, *ACTIVE_STATUSES),
    ).fetchall()


def _holidays_between(connection: sqlite3.Connection, start: date, end: date) -> set[date]:
    """Fetch the company holidays that fall inside a date range."""
    rows = connection.execute(
        "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    return {date.fromisoformat(row["holiday_date"]) for row in rows}


def _balance(leave_type: str, employee: sqlite3.Row, requests: list[sqlite3.Row]) -> Balance:
    """Turn database rows into the plain values build_balance expects."""
    as_tuples = [(row["leave_type"], date.fromisoformat(row["start_date"]), row["days"], row["status"])
                 for row in requests]
    return leave_rules.build_balance(leave_type, date.fromisoformat(employee["join_date"]),
                                     config.today(), as_tuples)


def _check(connection: sqlite3.Connection, employee_id: int, leave_type: str,
           start: date, end: date) -> int:
    """Gather everything check_request needs from the database, run it, return the days."""
    leave_rules.require_leave_type(leave_type)
    employee = _load_employee(connection, employee_id)
    requests = _active_requests(connection, employee_id)
    return leave_rules.check_request(
        leave_type, start, end,
        today=config.today(),
        join_date=date.fromisoformat(employee["join_date"]),
        holidays=_holidays_between(connection, start, end),
        other_requests=[(date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"]))
                        for row in requests],
        available=_balance(leave_type, employee, requests).available,
    )


def preview(employee_id: int, leave_type: str, start: date, end: date) -> int:
    """Return how many days a request would cost, or raise the rule it breaks; saves nothing.

    Used by the apply form to show the day count or the problem before sending.
    """
    with closing(db.connect()) as connection:
        return _check(connection, employee_id, leave_type, start, end)


def apply(employee_id: int, leave_type: str, start: date, end: date, reason: str) -> int:
    """Check and save a new pending request in one transaction; return its days.

    Checking and saving inside the same BEGIN IMMEDIATE transaction means a
    second request arriving at the same moment waits, then sees this one's
    reserved days, so the balance can never be overspent.
    """
    cleaned_reason = clean_text_field(reason, "Reason", required=True)
    with db.transaction() as connection:
        days = _check(connection, employee_id, leave_type, start, end)
        connection.execute(
            "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (employee_id, leave_type, start.isoformat(), end.isoformat(), days, cleaned_reason),
        )
    return days


def balances(employee_id: int) -> list[Balance]:
    """Return this year's balance for each leave type, worked out from the requests."""
    with closing(db.connect()) as connection:
        employee = _load_employee(connection, employee_id)
        requests = _active_requests(connection, employee_id)
    return [_balance(leave_type, employee, requests) for leave_type in LEAVE_TYPES]


def _load_request(connection: sqlite3.Connection, request_id: int) -> sqlite3.Row:
    """Fetch a request together with its owner's manager, for permission checks."""
    request = connection.execute(
        "SELECT r.*, e.manager_id FROM leave_requests r JOIN employees e ON e.id = r.employee_id"
        " WHERE r.id = ?",
        (request_id,),
    ).fetchone()
    if request is None:
        raise NotAllowed("That leave request does not exist.")
    return request


def _decide(request_id: int, decider: sqlite3.Row, new_status: str, note: str) -> None:
    """Approve or reject: check the right to decide, then that the request is still pending.

    The permission check comes first so nobody learns anything about requests
    they may not see.
    """
    cleaned_note = clean_text_field(note, "Note", required=False)
    with db.transaction() as connection:
        request = _load_request(connection, request_id)
        leave_rules.check_decide(decider["id"], decider["role"], request["employee_id"],
                                 request["manager_id"])
        if request["status"] != "pending":
            raise leave_rules.LeaveRuleError(f"This request is already {request['status']}.")
        connection.execute(
            "UPDATE leave_requests SET status = ?, decided_by = ?, decided_at = datetime('now'),"
            " decision_note = ? WHERE id = ?",
            (new_status, decider["id"], cleaned_note, request_id),
        )


def approve(request_id: int, decider: sqlite3.Row, note: str = "") -> None:
    """Approve a pending request; its days move from pending to approved."""
    _decide(request_id, decider, "approved", note)


def reject(request_id: int, decider: sqlite3.Row, note: str = "") -> None:
    """Reject a pending request; its reserved days return to the balance."""
    _decide(request_id, decider, "rejected", note)


def cancel(request_id: int, user: sqlite3.Row) -> None:
    """Cancel a pending or approved request if the rules allow; its days return."""
    with db.transaction() as connection:
        request = _load_request(connection, request_id)
        leave_rules.check_cancel(user["id"], user["role"], request["employee_id"], request["status"],
                                 date.fromisoformat(request["start_date"]), config.today())
        connection.execute("UPDATE leave_requests SET status = 'cancelled' WHERE id = ?", (request_id,))


def my_requests(employee_id: int) -> list[sqlite3.Row]:
    """Return a person's requests, newest dates first, with the decider's name."""
    return db.fetch_all(
        "SELECT r.*, d.name AS decided_by_name FROM leave_requests r"
        " LEFT JOIN employees d ON d.id = r.decided_by"
        " WHERE r.employee_id = ? ORDER BY r.start_date DESC, r.id DESC",
        (employee_id,),
    )


def team_requests(decider: sqlite3.Row) -> list[sqlite3.Row]:
    """Return the requests this person may decide: pending first, then the rest.

    HR sees everyone except themselves; anyone else sees their direct reports.
    This mirrors check_decide, which still guards every approve and reject.
    """
    select = (
        "SELECT r.*, e.name AS employee_name, e.employee_code, e.manager_id"
        " FROM leave_requests r JOIN employees e ON e.id = r.employee_id"
    )
    order = " ORDER BY r.status = 'pending' DESC, r.start_date DESC, r.id DESC"
    if decider["role"] == "hr_admin":
        return db.fetch_all(select + " WHERE r.employee_id <> ?" + order, (decider["id"],))
    return db.fetch_all(select + " WHERE e.manager_id = ?" + order, (decider["id"],))


def holidays_in_year(year: int) -> list[sqlite3.Row]:
    """Return the company holidays of one year, in date order."""
    return db.fetch_all(
        "SELECT holiday_date, name FROM holidays WHERE holiday_date BETWEEN ? AND ? ORDER BY holiday_date",
        (f"{year}-01-01", f"{year}-12-31"),
    )
