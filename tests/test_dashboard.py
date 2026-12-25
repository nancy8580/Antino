"""Tests for the role-based home dashboard and its counts."""

from datetime import date

import pytest

from app import db, leave_service
from app.services import attendance, dashboard

SANA = "sana.qureshi@northwind.example"      # HR admin
KAVYA = "kavya.raman@northwind.example"      # manager of the Data team (8 people)
ARJUN = "arjun.mehta@northwind.example"      # manager of Engineering
RITU = "ritu.saxena@northwind.example"       # Data, reports to Kavya
NIKHIL = "nikhil.agarwal@northwind.example"  # Data, reports to Kavya
ADITYA = "aditya.nair@northwind.example"     # Engineering, reports to Arjun
TODAY = date(2026, 3, 10)                    # a Tuesday


def person(email: str):
    return db.fetch_one("SELECT * FROM employees WHERE email = ?", (email,))


@pytest.fixture
def busy_day(client, monkeypatch):
    """Tuesday 10 March 2026: three marks, one person on approved leave, two pending requests."""
    monkeypatch.setenv("HRMS_TODAY", TODAY.isoformat())
    hr = person(SANA)
    attendance.mark(person(RITU)["id"], TODAY, "present", hr)
    attendance.mark(person(ADITYA)["id"], TODAY, "half_day", hr)
    attendance.mark(person(KAVYA)["id"], TODAY, "absent", hr)
    on_leave = leave_service.apply(person(NIKHIL)["id"], "casual", TODAY, TODAY, "family event")
    leave_service.approve(on_leave, person(KAVYA))
    leave_service.apply(person(RITU)["id"], "casual", date(2026, 3, 20), date(2026, 3, 20), "trip")
    leave_service.apply(person(ADITYA)["id"], "sick", date(2026, 3, 11), date(2026, 3, 11), "dentist")
    return client


def test_hr_counts_for_today(busy_day):
    numbers = dashboard.company(person(SANA), TODAY)
    assert numbers["headcount"] == 40
    # 37 people had joined by March; the three mid-2026 joiners are not counted.
    assert numbers["today"] == {"present": 1, "half_day": 1, "absent": 1, "leave": 1, "not_marked": 33}
    assert numbers["day_off"] == 0
    assert numbers["pending"] == 2


def test_deactivated_people_leave_the_headcount(busy_day):
    with db.transaction() as connection:
        connection.execute("UPDATE employees SET is_active = 0 WHERE id = ?", (person(RITU)["id"],))
    numbers = dashboard.company(person(SANA), TODAY)
    assert numbers["headcount"] == 39
    assert numbers["today"]["present"] == 0


def test_on_a_holiday_nobody_is_counted_as_not_marked(client, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-12-25")
    numbers = dashboard.company(person(SANA), date(2026, 12, 25))
    assert numbers["today"]["not_marked"] == 0
    assert numbers["day_off"] == 40


def test_manager_counts_only_their_own_team(busy_day):
    kavya = dashboard.team(person(KAVYA), TODAY)
    assert kavya["size"] == 8
    assert [p["name"] for p in kavya["on_leave"]] == ["Nikhil Agarwal"]
    assert kavya["pending"] == 1  # Ritu's; Aditya's belongs to Arjun
    arjun = dashboard.team(person(ARJUN), TODAY)
    assert arjun["on_leave"] == []
    assert arjun["pending"] == 1


def test_employee_card_shows_balances_status_and_own_pending(busy_day):
    card = dashboard.personal(person(RITU), TODAY)
    casual = next(b for b in card["balances"] if b.leave_type == "casual")
    assert casual.available == 2  # 3 credited by March, 1 reserved by the pending request
    assert card["today_kind"] == "present"
    assert [row["reason"] for row in card["pending"]] == ["trip"]


@pytest.mark.parametrize("email, sees, does_not_see", [
    (SANA, ["Company today", "Active employees", "<h2>Me</h2>"], ["<h2>My team</h2>"]),
    (KAVYA, ["My team", "On leave today", "Nikhil Agarwal", "<h2>Me</h2>"], ["Company today"]),
    (RITU, ["<h2>Me</h2>", "Today's attendance", "Present"], ["Company today", "My team"]),
])
def test_each_role_sees_its_own_cards(busy_day, log_in_as, email, sees, does_not_see):
    page = log_in_as(email).get("/").text
    for text in sees:
        assert text in page
    for text in does_not_see:
        assert text not in page


def test_empty_states_are_friendly(client, log_in_as, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", TODAY.isoformat())
    assert "Nobody in your team is on leave today." in log_in_as(KAVYA).get("/").text
    client.post("/logout")
    assert "No requests waiting for a decision." in log_in_as(RITU).get("/").text
