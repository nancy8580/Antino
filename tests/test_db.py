"""Tests for the schema and the transaction helper."""

import sqlite3

import pytest

from app import db

INSERT_EMPLOYEE = """
    INSERT INTO employees (employee_code, name, email, department, designation,
                           join_date, manager_id, role, password_hash)
    VALUES (?, ?, ?, 'Data', 'Analyst', ?, ?, ?, 'x')
"""


def add_employee(code="NW900", email="a@northwind.example", join_date="2026-01-05",
                 manager_id=None, role="employee") -> int:
    """Insert one employee with sensible defaults and return the new id."""
    with db.transaction() as connection:
        cursor = connection.execute(INSERT_EMPLOYEE,
                                    (code, "Test Person", email, join_date, manager_id, role))
        return cursor.lastrowid


@pytest.fixture(autouse=True)
def empty_database() -> None:
    db.init_db()


def test_init_db_creates_all_tables():
    names = {row["name"] for row in db.fetch_all("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"employees", "holidays", "attendance", "leave_requests"} <= names


def test_init_db_twice_keeps_existing_data():
    add_employee()
    db.init_db()
    assert db.fetch_one("SELECT COUNT(*) AS n FROM employees")["n"] == 1


def test_email_is_unique_ignoring_case():
    add_employee(code="NW901", email="same@northwind.example")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_employee(code="NW902", email="SAME@northwind.example")


def test_employee_code_is_unique():
    add_employee(code="NW901", email="one@northwind.example")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_employee(code="NW901", email="two@northwind.example")


@pytest.mark.parametrize("bad", [
    {"role": "superuser"},
    {"join_date": "2026-02-30"},
    {"join_date": "05/01/2026"},
    {"email": "not-an-email"},
])
def test_check_constraints_reject_bad_values(bad):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_employee(**bad)


def test_manager_must_exist():
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_employee(manager_id=999)


def test_leave_cannot_end_before_it_starts():
    employee_id = add_employee()
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        with db.transaction() as connection:
            connection.execute(
                "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason)"
                " VALUES (?, 'casual', '2026-03-10', '2026-03-09', 1, 'trip')",
                (employee_id,),
            )


def test_transaction_rolls_back_everything_on_error():
    with pytest.raises(RuntimeError):
        with db.transaction() as connection:
            connection.execute(INSERT_EMPLOYEE,
                               ("NW903", "Test", "t@northwind.example", "2026-01-05", None, "employee"))
            raise RuntimeError("something failed halfway")
    assert db.fetch_one("SELECT COUNT(*) AS n FROM employees")["n"] == 0


def test_transaction_holds_write_lock_from_the_start():
    """A second writer cannot start while the first transaction is open."""
    with db.transaction():
        other = sqlite3.connect(db.db_path(), isolation_level=None, timeout=0.1)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("BEGIN IMMEDIATE")
        other.close()


def test_init_db_adds_new_columns_to_an_older_database():
    """A database made before address/emergency_contact existed gets them, keeping its rows."""
    db.db_path().unlink()
    old_schema = db.SCHEMA.replace("    address            TEXT,\n", "").replace(
        "    emergency_contact  TEXT,\n", "")
    old = sqlite3.connect(db.db_path())
    old.executescript(old_schema)
    old.close()
    assert "address" not in {row["name"] for row in db.fetch_all("PRAGMA table_info(employees)")}
    add_employee()
    db.init_db()
    columns = {row["name"] for row in db.fetch_all("PRAGMA table_info(employees)")}
    assert {"address", "emergency_contact"} <= columns
    assert db.fetch_one("SELECT COUNT(*) AS n FROM employees")["n"] == 1


def make_old_attendance_table(with_row: bool) -> None:
    """Recreate the first attendance table (check-in and check-out times)."""
    connection = sqlite3.connect(db.db_path())
    connection.execute("DROP TABLE attendance")
    connection.execute("CREATE TABLE attendance (id INTEGER PRIMARY KEY, employee_id INTEGER,"
                       " work_date TEXT, check_in TEXT NOT NULL, check_out TEXT)")
    if with_row:
        connection.execute("INSERT INTO attendance (employee_id, work_date, check_in)"
                           " VALUES (1, '2026-03-02', '09:00')")
    connection.commit()
    connection.close()


def test_empty_old_attendance_table_is_replaced():
    make_old_attendance_table(with_row=False)
    db.init_db()
    columns = {row["name"] for row in db.fetch_all("PRAGMA table_info(attendance)")}
    assert "status" in columns and "check_in" not in columns


def test_old_attendance_table_with_rows_is_never_dropped():
    make_old_attendance_table(with_row=True)
    with pytest.raises(RuntimeError, match="old attendance table has rows"):
        db.init_db()
    assert db.fetch_one("SELECT COUNT(*) AS n FROM attendance")["n"] == 1
