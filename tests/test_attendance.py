"""Tests for attendance marking, the day sheet and the monthly calendar."""

from datetime import date

import pytest

from app import db, leave_service

SANA = "sana.qureshi@northwind.example"    # HR admin
KAVYA = "kavya.raman@northwind.example"    # manager of Ritu
RITU = "ritu.saxena@northwind.example"
NIKHIL = "nikhil.agarwal@northwind.example"
AISHA = "aisha.fernandes@northwind.example"  # joined 2026-06-15


@pytest.fixture(autouse=True)
def tuesday(monkeypatch):
    """Pretend today is Tuesday 10 March 2026, a normal working day."""
    monkeypatch.setenv("HRMS_TODAY", "2026-03-10")


def person_id(email: str) -> int:
    return db.fetch_one("SELECT id FROM employees WHERE email = ?", (email,))["id"]


def stored_mark(email: str, day: str) -> str | None:
    row = db.fetch_one("SELECT status FROM attendance WHERE employee_id = ? AND work_date = ?",
                       (person_id(email), day))
    return row["status"] if row else None


def mark(client, email: str, day: str, status: str):
    return client.post(f"/attendance/{person_id(email)}/mark", data={"day": day, "status": status})


# --- employees mark themselves -----------------------------------------------------

def test_employee_marks_today_and_can_change_it(log_in_as):
    client = log_in_as(RITU)
    assert "Marked Present" in mark(client, RITU, "2026-03-10", "present").text
    mark(client, RITU, "2026-03-10", "half_day")
    assert stored_mark(RITU, "2026-03-10") == "half_day"
    assert db.fetch_one("SELECT COUNT(*) AS n FROM attendance")["n"] == 1  # one mark per day


def test_employee_cannot_mark_yesterday(log_in_as):
    page = mark(log_in_as(RITU), RITU, "2026-03-09", "present").text
    assert "only mark today&#39;s attendance" in page
    assert stored_mark(RITU, "2026-03-09") is None


def test_employee_cannot_mark_someone_else(log_in_as):
    assert mark(log_in_as(RITU), NIKHIL, "2026-03-10", "present").status_code == 403
    assert stored_mark(NIKHIL, "2026-03-10") is None


def test_manager_cannot_mark_their_team(log_in_as):
    assert mark(log_in_as(KAVYA), RITU, "2026-03-10", "present").status_code == 403


# --- HR marks and corrects ---------------------------------------------------------

def test_hr_corrects_a_past_day(log_in_as):
    client = log_in_as(SANA)
    mark(client, RITU, "2026-03-02", "absent")
    mark(client, RITU, "2026-03-02", "present")
    assert stored_mark(RITU, "2026-03-02") == "present"


def test_future_date_is_refused_even_for_hr(log_in_as):
    page = mark(log_in_as(SANA), RITU, "2026-03-11", "present").text
    assert "is in the future" in page
    assert stored_mark(RITU, "2026-03-11") is None


def test_date_before_joining_is_refused(log_in_as, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-06-16")
    page = mark(log_in_as(SANA), AISHA, "2026-06-12", "present").text
    assert "before the joining date" in page


def test_absent_on_a_weekend_or_holiday_is_refused(log_in_as, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-04-06")
    client = log_in_as(SANA)
    assert "absent on a weekend" in mark(client, RITU, "2026-03-07", "absent").text
    assert "absent on a holiday (Good Friday)" in mark(client, RITU, "2026-04-03", "absent").text
    assert stored_mark(RITU, "2026-03-07") is None and stored_mark(RITU, "2026-04-03") is None


def test_approved_leave_cannot_be_overwritten(log_in_as):
    ritu = person_id(RITU)
    request_id = leave_service.apply(ritu, "sick", date(2026, 3, 9), date(2026, 3, 9), "flu")
    leave_service.approve(request_id, db.fetch_one("SELECT * FROM employees WHERE id = ?", (person_id(KAVYA),)))
    page = mark(log_in_as(SANA), RITU, "2026-03-09", "present").text
    assert "approved sick leave, so it cannot be marked" in page
    assert stored_mark(RITU, "2026-03-09") is None


def test_deactivated_employee_cannot_be_marked(log_in_as):
    with db.transaction() as connection:
        connection.execute("UPDATE employees SET is_active = 0 WHERE id = ?", (person_id(NIKHIL),))
    page = mark(log_in_as(SANA), NIKHIL, "2026-03-10", "present").text
    assert "only be marked for an active employee" in page


# --- the day sheet ------------------------------------------------------------------

def test_day_sheet_marks_many_and_reports_refused_rows(log_in_as):
    client = log_in_as(SANA)
    page = client.post("/attendance/day", data={
        "day": "2026-03-07",  # a Saturday: present is fine, absent is not
        "employee_id": [str(person_id(RITU)), str(person_id(NIKHIL)), str(person_id(KAVYA))],
        "status": ["present", "absent", ""],
    }).text
    assert "Saved 1 mark(s)." in page
    assert "Nikhil Agarwal: Nobody can be marked absent on a weekend." in page
    assert stored_mark(RITU, "2026-03-07") == "present"
    assert stored_mark(KAVYA, "2026-03-07") is None  # "No change" left alone


def test_day_sheet_lists_only_people_who_had_joined(log_in_as):
    page = log_in_as(SANA).get("/attendance/day", params={"day": "2026-03-10"}).text
    assert "Ritu Saxena" in page
    assert "Aisha Fernandes" not in page


@pytest.mark.parametrize("email", [KAVYA, RITU])
def test_day_sheet_is_hr_only(log_in_as, email):
    client = log_in_as(email)
    assert client.get("/attendance/day").status_code == 403
    assert client.post("/attendance/day", data={"day": "2026-03-10"}).status_code == 403


# --- the monthly calendar --------------------------------------------------------------

def test_calendar_shows_marks_leave_holidays_weekends_and_totals(log_in_as, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-04-08")
    ritu = person_id(RITU)
    request_id = leave_service.apply(ritu, "casual", date(2026, 4, 6), date(2026, 4, 6), "errand")
    leave_service.approve(request_id, db.fetch_one("SELECT * FROM employees WHERE id = ?", (person_id(KAVYA),)))
    client = log_in_as(SANA)
    mark(client, RITU, "2026-04-01", "present")
    mark(client, RITU, "2026-04-02", "half_day")
    page = client.get(f"/attendance/{ritu}", params={"month": "2026-04"}).text
    assert "April 2026" in page
    assert "Good Friday" in page
    assert "Present: <strong>1</strong>" in page
    assert "Half-day: <strong>1</strong>" in page
    assert "On leave: <strong>1</strong>" in page
    assert "Holiday: <strong>1</strong>" in page
    assert "Weekend: <strong>8</strong>" in page
    assert "Not marked: <strong>2</strong>" in page   # 7 Apr and 8 Apr (today)
    assert "Days worked (half-days count as &frac12;): <strong>1.5</strong>" in page


def test_employee_opening_another_calendar_gets_the_same_403(log_in_as):
    client = log_in_as(RITU)
    other = client.get(f"/attendance/{person_id(NIKHIL)}")
    missing = client.get("/attendance/99999")
    assert other.status_code == missing.status_code == 403
    assert other.text == missing.text


def test_attendance_link_goes_to_own_calendar(log_in_as):
    response = log_in_as(RITU).get("/attendance", follow_redirects=False)
    assert response.headers["location"] == f"/attendance/{person_id(RITU)}"
