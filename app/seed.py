"""Load employees and holidays from seed/ into an empty database on first start.

Files can be .csv or .xlsx with common column names and date formats. Bad rows
are never dropped silently: each one is reported with its row number.
"""

import csv
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from app import config, db
from app.security import hash_password

# Every seeded account gets this password (documented in the README).
DEMO_PASSWORD = "Northwind@2026"

# Our field name -> column headings we recognise, after normalise_heading().
EMPLOYEE_COLUMNS = {
    "employee_code": ["employee id", "employee code", "emp id", "emp code", "emp no",
                      "employee no", "employee number", "code", "id"],
    "name": ["name", "full name", "employee name"],
    "email": ["email", "email address", "work email", "official email", "e mail"],
    "phone": ["phone", "phone number", "mobile", "mobile number", "contact number", "contact"],
    "department": ["department", "dept", "team"],
    "designation": ["designation", "title", "job title", "position"],
    "join_date": ["join date", "joining date", "date of joining", "doj", "start date",
                  "hire date", "date joined"],
    "manager_code": ["manager id", "manager code", "manager employee id", "reports to",
                     "reporting manager", "manager"],
    "role": ["role", "access role", "system role", "portal role", "access level"],
}
EMPLOYEE_REQUIRED = ["employee_code", "name", "email", "department", "designation", "join_date"]

HOLIDAY_COLUMNS = {
    "holiday_date": ["date", "holiday date", "day"],
    "name": ["name", "holiday", "holiday name", "occasion", "description"],
}
HOLIDAY_REQUIRED = ["holiday_date", "name"]

# Day-first formats, as used in India. 03/04/2026 means 3 April, never 4 March.
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"]

ROLE_NAMES = {
    "hr admin": "hr_admin", "hr": "hr_admin", "admin": "hr_admin", "hr administrator": "hr_admin",
    "manager": "manager", "line manager": "manager", "people manager": "manager",
    "employee": "employee", "staff": "employee", "team member": "employee", "": "employee",
}

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SeedFileError(Exception):
    """A whole file cannot be used (missing, or missing a required column)."""


@dataclass
class SeedReport:
    """What the seed run did, so it can be shown to whoever started the app."""

    employees_added: int = 0
    holidays_added: int = 0
    problems: list[str] = field(default_factory=list)


@dataclass
class SeedRow:
    """One valid row from a seed file, with its row number for later messages."""

    file_name: str
    row_number: int
    values: dict[str, str]


def normalise_heading(text: object) -> str:
    """Lower-case a heading and turn punctuation into spaces: 'Emp_ID ' -> 'emp id'."""
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def clean_text(value: object) -> str:
    """Turn any cell value into trimmed text.

    Excel stores 9876543210 as the number 9876543210.0; this keeps it as
    '9876543210' instead of adding '.0'.
    """
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_date(value: object) -> str:
    """Return a cell value as a YYYY-MM-DD string, accepting common formats.

    Excel date cells arrive as datetime objects; text is tried against each
    format in DATE_FORMATS.
    """
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = clean_text(value)
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"'{text}' is not a date we recognise (use YYYY-MM-DD or DD/MM/YYYY)")


def parse_role(value: object) -> str:
    """Map a role written in the file ('HR Admin', 'Staff', blank) to a stored role."""
    key = normalise_heading(value)
    if key not in ROLE_NAMES:
        raise ValueError(f"role '{clean_text(value)}' is not one of HR Admin, Manager or Employee")
    return ROLE_NAMES[key]


def parse_employee(record: dict[str, object]) -> dict[str, str]:
    """Check one employee record and return clean values ready to store."""
    for field_name in EMPLOYEE_REQUIRED:
        if not clean_text(record[field_name]):
            raise ValueError(f"{field_name.replace('_', ' ')} is missing")
    email = clean_text(record["email"]).lower()
    if not EMAIL_PATTERN.match(email):
        raise ValueError(f"email '{email}' is not a valid email address")
    code = clean_text(record["employee_code"]).upper()
    manager_code = clean_text(record["manager_code"]).upper()
    if manager_code == code:
        raise ValueError(f"{code} cannot be their own manager")
    return {
        "employee_code": code,
        "name": clean_text(record["name"]),
        "email": email,
        "phone": clean_text(record["phone"]),
        "department": clean_text(record["department"]),
        "designation": clean_text(record["designation"]),
        "join_date": parse_date(record["join_date"]),
        "manager_code": manager_code,
        "role": parse_role(record["role"]),
    }


def parse_holiday(record: dict[str, object]) -> dict[str, str]:
    """Check one holiday record and return clean values ready to store."""
    name = clean_text(record["name"])
    if not name:
        raise ValueError("holiday name is missing")
    return {"holiday_date": parse_date(record["holiday_date"]), "name": name}


def find_seed_file(stem: str) -> Path:
    """Find seed/<stem>.xlsx or seed/<stem>.csv, preferring the spreadsheet."""
    for suffix in (".xlsx", ".csv"):
        path = config.seed_dir() / f"{stem}{suffix}"
        if path.exists():
            return path
    raise SeedFileError(f"no {stem}.xlsx or {stem}.csv found in {config.seed_dir()}")


def read_rows(path: Path) -> list[list[object]]:
    """Read every row of a .csv or .xlsx file (the first sheet), heading row included."""
    if path.suffix.lower() == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            return [list(row) for row in workbook.active.iter_rows(values_only=True)]
        finally:
            workbook.close()
    # utf-8-sig also reads files saved by Excel, which start with a hidden marker.
    with path.open(newline="", encoding="utf-8-sig") as file:
        return list(csv.reader(file))


def cell_value(row: list[object], index: int | None) -> object:
    """Return the cell at index, or None if the column is absent or the row is short."""
    if index is None or index >= len(row):
        return None
    return row[index]


def map_columns(headings: list[object], columns: dict[str, list[str]],
                required: list[str]) -> dict[str, int]:
    """Work out which column number holds each field, using the recognised names."""
    positions = {normalise_heading(heading): index for index, heading in enumerate(headings)}
    found = {}
    for field_name, names in columns.items():
        for name in names:
            if name in positions:
                found[field_name] = positions[name]
                break
    missing = [name for name in required if name not in found]
    if missing:
        raise SeedFileError(f"missing column(s): {', '.join(missing)}")
    return found


def load_file(stem: str, columns: dict[str, list[str]], required: list[str],
              parse_record: Callable[[dict[str, object]], dict[str, str]],
              unique_fields: list[str], report: SeedReport) -> list[SeedRow]:
    """Read one seed file and return its valid rows, reporting every bad row.

    Row numbers match what a person sees in Excel: the heading is row 1.
    unique_fields catches duplicates inside the file (two rows, same email).
    """
    try:
        path = find_seed_file(stem)
        rows = read_rows(path)
        positions = map_columns(rows[0] if rows else [], columns, required)
    except SeedFileError as error:
        report.problems.append(f"{stem}: {error}")
        return []
    seen: dict[tuple[str, str], int] = {}
    valid = []
    for row_number, row in enumerate(rows[1:], start=2):
        if all(clean_text(cell) == "" for cell in row):
            continue
        record = {name: cell_value(row, positions.get(name)) for name in columns}
        try:
            values = parse_record(record)
            for name in unique_fields:
                earlier = seen.get((name, values[name]))
                if earlier:
                    raise ValueError(f"{name.replace('_', ' ')} '{values[name]}' "
                                     f"is already used in row {earlier}")
        except ValueError as error:
            report.problems.append(f"{path.name} row {row_number}: {error}; row skipped")
            continue
        for name in unique_fields:
            seen[(name, values[name])] = row_number
        valid.append(SeedRow(path.name, row_number, values))
    return valid


def insert_employees(connection: sqlite3.Connection, rows: list[SeedRow]) -> None:
    """First pass: add every employee without a manager, each with the demo password."""
    for row in rows:
        values = row.values
        connection.execute(
            "INSERT INTO employees (employee_code, name, email, phone, department,"
            " designation, join_date, role, password_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (values["employee_code"], values["name"], values["email"], values["phone"],
             values["department"], values["designation"], values["join_date"],
             values["role"], hash_password(DEMO_PASSWORD)),
        )


def link_managers(connection: sqlite3.Connection, rows: list[SeedRow], report: SeedReport) -> None:
    """Second pass: set each manager now that everyone exists.

    Needed because a manager can appear further down the file than the people
    who report to them.
    """
    for row in rows:
        manager_code = row.values["manager_code"]
        if not manager_code:
            continue
        cursor = connection.execute(
            "UPDATE employees SET manager_id = (SELECT id FROM employees WHERE employee_code = ?)"
            " WHERE employee_code = ? AND EXISTS (SELECT 1 FROM employees WHERE employee_code = ?)",
            (manager_code, row.values["employee_code"], manager_code),
        )
        if cursor.rowcount == 0:
            report.problems.append(
                f"{row.file_name} row {row.row_number}: manager '{manager_code}' not found; "
                f"{row.values['employee_code']} was added without a manager"
            )


def insert_holidays(connection: sqlite3.Connection, rows: list[SeedRow]) -> None:
    """Add every valid holiday."""
    for row in rows:
        connection.execute("INSERT INTO holidays (holiday_date, name) VALUES (?, ?)",
                           (row.values["holiday_date"], row.values["name"]))


def seed_if_empty() -> SeedReport | None:
    """Load the seed files if the database has no employees yet; otherwise do nothing.

    Returns None when nothing was loaded, so restarts never duplicate or
    overwrite data. The emptiness check runs inside the write transaction, so
    two copies of the app starting together cannot both seed.
    """
    report = SeedReport()
    with db.transaction() as connection:
        if connection.execute("SELECT COUNT(*) FROM employees").fetchone()[0] > 0:
            return None
        employees = load_file("employees", EMPLOYEE_COLUMNS, EMPLOYEE_REQUIRED, parse_employee,
                              ["employee_code", "email"], report)
        holidays = load_file("holidays", HOLIDAY_COLUMNS, HOLIDAY_REQUIRED, parse_holiday,
                             ["holiday_date"], report)
        insert_employees(connection, employees)
        link_managers(connection, employees, report)
        insert_holidays(connection, holidays)
    report.employees_added = len(employees)
    report.holidays_added = len(holidays)
    return report


def print_report(report: SeedReport | None) -> None:
    """Show the result of seeding in the terminal that started the app."""
    if report is None:
        return
    print(f"Seeded {report.employees_added} employees and {report.holidays_added} holidays "
          f"from {config.seed_dir()}.")
    for problem in report.problems:
        print(f"  Seed problem: {problem}")
