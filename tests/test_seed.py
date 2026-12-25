"""Tests for loading the seed files."""

import csv
from datetime import datetime

import pytest
from openpyxl import Workbook

from app import db, seed
from app.main import create_app
from app.security import verify_password


def count(table: str) -> int:
    return db.fetch_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]


def employee(code: str):
    return db.fetch_one("SELECT * FROM employees WHERE employee_code = ?", (code,))


def write_csv(folder, name, rows) -> None:
    with (folder / name).open("w", newline="", encoding="utf-8") as file:
        csv.writer(file).writerows(rows)


@pytest.fixture
def seed_folder(tmp_path, monkeypatch):
    """An empty seed folder for a test's own files, and an empty database."""
    folder = tmp_path / "seed"
    folder.mkdir()
    monkeypatch.setenv("HRMS_SEED_DIR", str(folder))
    write_csv(folder, "holidays.csv", [["date", "name"], ["2026-01-26", "Republic Day"]])
    db.init_db()
    return folder


# --- The real sample files -------------------------------------------------

def test_sample_files_seed_40_employees_and_14_holidays(seeded_db):
    assert count("employees") == 40
    assert count("holidays") == 14


def test_sample_roles_and_managers(seeded_db):
    roles = {row["role"]: row["n"] for row in
             db.fetch_all("SELECT role, COUNT(*) AS n FROM employees GROUP BY role")}
    assert roles == {"hr_admin": 1, "manager": 4, "employee": 35}
    hr_admin = db.fetch_one("SELECT * FROM employees WHERE role = 'hr_admin'")
    assert hr_admin["manager_id"] == employee("NW004")["id"]
    assert employee("NW017")["manager_id"] == employee("NW001")["id"]


def test_sample_has_three_mid_2026_joiners(seeded_db):
    joiners = db.fetch_all("SELECT * FROM employees WHERE join_date >= '2026-06-01'")
    assert len(joiners) == 3


def test_seeded_users_have_the_demo_password(seeded_db):
    assert verify_password(seed.DEMO_PASSWORD, employee("NW005")["password_hash"])


def test_seed_does_nothing_when_database_has_data(seeded_db):
    assert seed.seed_if_empty() is None
    assert count("employees") == 40


def test_restart_keeps_data(seeded_db):
    with db.transaction() as connection:
        connection.execute("UPDATE employees SET phone = '+91 99999 99999' WHERE employee_code = 'NW010'")
    create_app()  # a second start on the same data folder
    assert count("employees") == 40
    assert employee("NW010")["phone"] == "+91 99999 99999"


# --- Loader behaviour with small files ---------------------------------------

def test_common_column_names_and_date_formats(seed_folder):
    write_csv(seed_folder, "employees.csv", [
        ["Emp ID", "Full Name", "Email Address", "Mobile", "Dept", "Job Title",
         "Date of Joining", "Reports To", "Access Role"],
        ["nw101", "Asha Rao", "Asha.Rao@Northwind.example", "9000000001", "Data", "Lead",
         "02/03/2026", "", "Manager"],
        ["NW102", "Ben Roy", "ben.roy@northwind.example", "", "Data", "Analyst",
         "5 Mar 2026", "NW101", "staff"],
    ])
    report = seed.seed_if_empty()
    assert report.problems == []
    asha, ben = employee("NW101"), employee("NW102")
    assert asha["email"] == "asha.rao@northwind.example"
    assert asha["join_date"] == "2026-03-02"
    assert asha["role"] == "manager"
    assert ben["join_date"] == "2026-03-05"
    assert ben["role"] == "employee"
    assert ben["manager_id"] == asha["id"]


def test_manager_listed_after_report_is_still_linked(seed_folder):
    write_csv(seed_folder, "employees.csv", [
        ["employee_id", "name", "email", "department", "designation", "join_date", "manager_id"],
        ["NW201", "Report First", "r@northwind.example", "Sales", "Rep", "2026-01-05", "NW202"],
        ["NW202", "Manager Later", "m@northwind.example", "Sales", "Head", "2026-01-05", ""],
    ])
    seed.seed_if_empty()
    assert employee("NW201")["manager_id"] == employee("NW202")["id"]


def test_xlsx_file_with_real_date_cells(seed_folder):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Employee Code", "Name", "Email", "Phone", "Department", "Designation", "DOJ"])
    sheet.append(["NW301", "Excel Person", "x@northwind.example", 9000000003.0, "Ops", "Clerk",
                  datetime(2026, 7, 1)])
    workbook.save(seed_folder / "employees.xlsx")
    report = seed.seed_if_empty()
    assert report.problems == []
    row = employee("NW301")
    assert row["join_date"] == "2026-07-01"
    assert row["phone"] == "9000000003"


def test_bad_rows_are_reported_with_row_numbers(seed_folder):
    write_csv(seed_folder, "employees.csv", [
        ["employee_id", "name", "email", "department", "designation", "join_date", "manager_id", "role"],
        ["NW401", "Good One", "good@northwind.example", "Data", "Analyst", "2026-01-05", "", ""],
        ["NW402", "Bad Email", "not-an-email", "Data", "Analyst", "2026-01-05", "", ""],
        ["NW403", "Bad Date", "date@northwind.example", "Data", "Analyst", "31/31/2026", "", ""],
        ["NW404", "Copy", "GOOD@northwind.example", "Data", "Analyst", "2026-01-05", "", ""],
        ["NW405", "No Boss", "boss@northwind.example", "Data", "Analyst", "2026-01-05", "NW999", ""],
        ["NW406", "", "blank@northwind.example", "Data", "Analyst", "2026-01-05", "", ""],
        ["NW407", "Odd Role", "role@northwind.example", "Data", "Analyst", "2026-01-05", "", "Boss"],
    ])
    report = seed.seed_if_empty()
    problems = "\n".join(report.problems)
    assert "row 3: email 'not-an-email' is not a valid email address" in problems
    assert "row 4: '31/31/2026' is not a date we recognise" in problems
    assert "row 5: email 'good@northwind.example' is already used in row 2" in problems
    assert "row 6: manager 'NW999' not found; NW405 was added without a manager" in problems
    assert "row 7: name is missing" in problems
    assert "row 8: role 'Boss' is not one of" in problems
    assert report.employees_added == 2
    assert {row["employee_code"] for row in db.fetch_all("SELECT employee_code FROM employees")} \
        == {"NW401", "NW405"}


def test_missing_required_column_is_reported(seed_folder):
    write_csv(seed_folder, "employees.csv", [["employee_id", "name"], ["NW501", "Only Name"]])
    report = seed.seed_if_empty()
    assert report.problems == ["employees: missing column(s): email, department, designation, join_date"]
    assert count("employees") == 0


def test_missing_file_is_reported(seed_folder):
    report = seed.seed_if_empty()
    assert "employees: no employees.xlsx or employees.csv found" in report.problems[0]
