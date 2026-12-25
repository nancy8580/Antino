"""Database work for employees: lookups, search, add, edit, deactivate, reactivate."""

import sqlite3

from app import db, employee_rules
from app.exceptions import RuleError
from app.passwords import hash_password, verify_password

# Columns HR can set on the add/edit form, in the order used by the SQL below.
HR_COLUMNS = ("employee_code", "name", "email", "phone", "department", "designation",
              "join_date", "role", "manager_id", "address", "emergency_contact")

AUTO_CANCEL_NOTE = "Cancelled automatically because the employee was deactivated."


def find_by_email(email: str) -> sqlite3.Row | None:
    """Look up an employee by email (any letter case), active or not, for login."""
    return db.fetch_one("SELECT * FROM employees WHERE email = ?", (email.strip().lower(),))


def find_by_id(employee_id: int) -> sqlite3.Row | None:
    """Look up an employee by id, active or not, with their manager's name."""
    return db.fetch_one(
        "SELECT e.*, m.name AS manager_name FROM employees e"
        " LEFT JOIN employees m ON m.id = e.manager_id WHERE e.id = ?",
        (employee_id,),
    )


def search(query: str, include_inactive: bool) -> list[sqlite3.Row]:
    """Find employees whose name, ID, email or department contains the search text.

    instr() is used instead of LIKE so characters such as % and _ in the search
    text are matched literally, with no escaping needed.
    """
    needle = query.strip().lower()
    return db.fetch_all(
        "SELECT e.*, m.name AS manager_name FROM employees e"
        " LEFT JOIN employees m ON m.id = e.manager_id"
        " WHERE (instr(lower(e.name), ?) OR instr(lower(e.employee_code), ?)"
        "        OR instr(lower(e.email), ?) OR instr(lower(e.department), ?))"
        "   AND (? OR e.is_active = 1)"
        " ORDER BY e.is_active DESC, e.name",
        (needle, needle, needle, needle, int(include_inactive)),
    )


def manager_choices() -> list[sqlite3.Row]:
    """Return active people who can have a team, for the manager drop-down."""
    return db.fetch_all(
        "SELECT id, name, employee_code FROM employees"
        " WHERE is_active = 1 AND role IN ('manager', 'hr_admin') ORDER BY name"
    )


def direct_reports(manager_id: int) -> list[sqlite3.Row]:
    """Return a person's active direct reports, by name."""
    return db.fetch_all(
        "SELECT id, name, employee_code, designation FROM employees"
        " WHERE manager_id = ? AND is_active = 1 ORDER BY name",
        (manager_id,),
    )


def _manager_map(connection: sqlite3.Connection) -> dict[int, int | None]:
    """Return everyone's manager id, for the reporting-loop check."""
    return {row["id"]: row["manager_id"] for row in connection.execute("SELECT id, manager_id FROM employees")}


def _count(connection: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    """Run a COUNT(*) query and return the number."""
    return connection.execute(sql, params).fetchone()[0]


def _active_reports(connection: sqlite3.Connection, employee_id: int) -> int:
    """Count a person's active direct reports."""
    return _count(connection, "SELECT COUNT(*) FROM employees WHERE manager_id = ? AND is_active = 1",
                  (employee_id,))


def _check_unique(connection: sqlite3.Connection, fields: dict, own_id: int | None) -> None:
    """Refuse an employee ID or email that someone else already uses, naming who."""
    for column, label in (("employee_code", "Employee ID"), ("email", "Email")):
        other = connection.execute(
            f"SELECT name FROM employees WHERE {column} = ? AND id IS NOT ?", (fields[column], own_id)
        ).fetchone()
        if other:
            raise RuleError(f"{label} {fields[column]} is already used by {other['name']}.")


def _check_hr_fields(connection: sqlite3.Connection, fields: dict,
                     current: sqlite3.Row | None) -> None:
    """Run every rule for an add or edit: unique ID and email, valid manager, safe role change."""
    own_id = current["id"] if current else None
    _check_unique(connection, fields, own_id)
    manager = None
    if fields["manager_id"] is not None:
        manager = connection.execute("SELECT name, role, is_active FROM employees WHERE id = ?",
                                     (fields["manager_id"],)).fetchone()
    employee_rules.check_manager_choice(own_id, manager, fields["manager_id"], _manager_map(connection))
    if current:
        active_hr = _count(connection, "SELECT COUNT(*) FROM employees WHERE role = 'hr_admin' AND is_active = 1")
        employee_rules.check_role_change(current["role"], fields["role"],
                                         _active_reports(connection, own_id), active_hr)


def create(fields: dict, password: str, confirm: str) -> int:
    """Add a new employee with a starting password; return their id."""
    employee_rules.check_new_password(password, confirm)
    password_hash = hash_password(password)  # slow on purpose, so done before taking the lock
    with db.transaction() as connection:
        _check_hr_fields(connection, fields, None)
        cursor = connection.execute(
            f"INSERT INTO employees ({', '.join(HR_COLUMNS)}, password_hash)"
            f" VALUES ({', '.join('?' for _ in HR_COLUMNS)}, ?)",
            (*(fields[column] for column in HR_COLUMNS), password_hash),
        )
        return cursor.lastrowid


def _load(connection: sqlite3.Connection, employee_id: int) -> sqlite3.Row:
    """Fetch one employee inside a transaction, or refuse if the id is unknown."""
    row = connection.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if row is None:
        raise RuleError("That employee does not exist.")
    return row


def update_by_hr(employee_id: int, fields: dict) -> None:
    """Save HR's changes to any field of an employee record."""
    with db.transaction() as connection:
        _check_hr_fields(connection, fields, _load(connection, employee_id))
        assignments = ", ".join(f"{column} = ?" for column in HR_COLUMNS)
        connection.execute(f"UPDATE employees SET {assignments} WHERE id = ?",
                           (*(fields[column] for column in HR_COLUMNS), employee_id))


def update_profile(employee_id: int, fields: dict) -> None:
    """Save the three fields a person may change on their own record.

    Only these columns appear in the SQL, so nothing else can change here,
    whatever the form contained.
    """
    with db.transaction() as connection:
        connection.execute(
            "UPDATE employees SET phone = ?, address = ?, emergency_contact = ? WHERE id = ?",
            (fields["phone"], fields["address"], fields["emergency_contact"], employee_id),
        )


def change_password(employee_id: int, current_password: str, new_password: str, confirm: str) -> None:
    """Change a person's own password after checking their current one."""
    employee_rules.check_new_password(new_password, confirm)
    employee = find_by_id(employee_id)
    if employee is None or not verify_password(current_password, employee["password_hash"]):
        raise RuleError("Your current password is not correct.")
    new_hash = hash_password(new_password)
    with db.transaction() as connection:
        connection.execute("UPDATE employees SET password_hash = ? WHERE id = ?", (new_hash, employee_id))


def deactivate(employee_id: int, actor: sqlite3.Row) -> int:
    """Deactivate an employee and cancel their pending leave; return how many were cancelled.

    Nothing is deleted: their record, attendance and leave history all stay.
    Login stops at once because current_user() checks is_active on every request.
    """
    with db.transaction() as connection:
        employee = _load(connection, employee_id)
        employee_rules.check_deactivate(actor["id"], employee_id, _active_reports(connection, employee_id))
        if not employee["is_active"]:
            raise RuleError(f"{employee['name']} is already deactivated.")
        connection.execute("UPDATE employees SET is_active = 0 WHERE id = ?", (employee_id,))
        cursor = connection.execute(
            "UPDATE leave_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now'),"
            " decision_note = ? WHERE employee_id = ? AND status = 'pending'",
            (actor["id"], AUTO_CANCEL_NOTE, employee_id),
        )
        return cursor.rowcount


def reactivate(employee_id: int) -> None:
    """Let a deactivated employee log in again; their history is still there."""
    with db.transaction() as connection:
        employee = _load(connection, employee_id)
        if employee["is_active"]:
            raise RuleError(f"{employee['name']} is already active.")
        connection.execute("UPDATE employees SET is_active = 1 WHERE id = ?", (employee_id,))
