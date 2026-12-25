"""Tests for Team leave: who can see and decide which requests, enforced on the server."""

from datetime import date

import pytest

from app import db, leave_service

KAVYA = "kavya.raman@northwind.example"    # manager of the Data team
ARJUN = "arjun.mehta@northwind.example"    # manager of Engineering
SANA = "sana.qureshi@northwind.example"    # HR admin, reports to Meera
RITU = "ritu.saxena@northwind.example"     # Data team, reports to Kavya
ADITYA = "aditya.nair@northwind.example"   # Engineering, reports to Arjun


@pytest.fixture(autouse=True)
def march(monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-03-10")


def person(email: str):
    return db.fetch_one("SELECT * FROM employees WHERE email = ?", (email,))


def request_for(email: str, start: str = "2026-03-16", end: str = "2026-03-17") -> int:
    """Create a pending casual request for this person and return its id."""
    employee_id = person(email)["id"]
    leave_service.apply(employee_id, "casual", date.fromisoformat(start), date.fromisoformat(end),
                        "trip")
    return db.fetch_one("SELECT MAX(id) AS id FROM leave_requests WHERE employee_id = ?",
                        (employee_id,))["id"]


def status_of(request_id: int) -> str:
    return db.fetch_one("SELECT status FROM leave_requests WHERE id = ?", (request_id,))["status"]


def test_employee_cannot_open_team_leave(log_in_as):
    response = log_in_as(RITU).get("/team/leave")
    assert response.status_code == 403
    assert "This is not available to you" in response.text


def test_team_link_shown_only_to_managers_and_hr(log_in_as, client):
    assert "Team leave" not in log_in_as(RITU).get("/").text
    client.post("/logout")
    assert "Team leave" in log_in_as(KAVYA).get("/").text


def test_manager_sees_only_direct_reports_with_pending_first(log_in_as):
    decided = request_for(RITU, "2026-03-02", "2026-03-02")
    leave_service.approve(decided, person(KAVYA))
    request_for(RITU, "2026-03-16", "2026-03-16")
    request_for(ADITYA)
    page = log_in_as(KAVYA).get("/team/leave").text
    assert "Waiting for a decision (1)" in page
    assert page.index("Mon 16 Mar 2026") < page.index("Mon 2 Mar 2026")
    assert "Aditya Nair" not in page


def test_manager_approves_with_a_note(log_in_as):
    request_id = request_for(RITU)
    page = log_in_as(KAVYA).post(f"/team/leave/{request_id}/approve", data={"note": "Have fun"}).text
    assert "Request approved." in page
    row = db.fetch_one("SELECT * FROM leave_requests WHERE id = ?", (request_id,))
    assert row["status"] == "approved"
    assert row["decision_note"] == "Have fun"
    assert row["decided_by"] == person(KAVYA)["id"]


def test_reject_without_a_note_returns_the_days(log_in_as):
    request_id = request_for(RITU)
    page = log_in_as(KAVYA).post(f"/team/leave/{request_id}/reject").text
    assert "Request rejected." in page
    assert status_of(request_id) == "rejected"
    casual = leave_service.balances(person(RITU)["id"])[0]
    assert casual.available == 3


def test_manager_cannot_approve_another_teams_leave_by_posting_to_the_url(log_in_as):
    request_id = request_for(RITU)
    response = log_in_as(ARJUN).post(f"/team/leave/{request_id}/approve")
    assert response.status_code == 403
    assert "You can only decide leave for your direct reports." in response.text
    assert status_of(request_id) == "pending"


def test_manager_cannot_reject_another_teams_leave_by_posting_to_the_url(log_in_as):
    request_id = request_for(RITU)
    assert log_in_as(ARJUN).post(f"/team/leave/{request_id}/reject").status_code == 403
    assert status_of(request_id) == "pending"


def test_employee_cannot_approve_by_posting_to_the_url(log_in_as):
    request_id = request_for(ADITYA)
    assert log_in_as(RITU).post(f"/team/leave/{request_id}/approve").status_code == 403
    assert status_of(request_id) == "pending"


@pytest.mark.parametrize("email", [KAVYA, SANA])
def test_nobody_can_approve_their_own_leave(log_in_as, email):
    request_id = request_for(email)
    response = log_in_as(email).post(f"/team/leave/{request_id}/approve")
    assert response.status_code == 403
    assert "You cannot approve or reject your own leave." in response.text
    assert status_of(request_id) == "pending"


def test_unknown_request_id_gets_403(log_in_as):
    assert log_in_as(KAVYA).post("/team/leave/99999/approve").status_code == 403


def test_already_decided_request_shows_a_clear_message(log_in_as):
    request_id = request_for(RITU)
    client = log_in_as(KAVYA)
    client.post(f"/team/leave/{request_id}/approve")
    page = client.post(f"/team/leave/{request_id}/reject").text
    assert "This request is already approved." in page
    assert status_of(request_id) == "approved"


def test_hr_sees_everyone_but_themselves_and_decides_for_a_manager(log_in_as):
    manager_request = request_for(KAVYA)
    request_for(SANA)
    client = log_in_as(SANA)
    page = client.get("/team/leave").text
    assert "Kavya Raman" in page
    assert "Sana Qureshi</td>" not in page and "NW005" not in page
    client.post(f"/team/leave/{manager_request}/approve")
    assert status_of(manager_request) == "approved"


def test_hr_can_cancel_approved_leave_from_the_team_page(log_in_as, monkeypatch):
    request_id = request_for(RITU)
    leave_service.approve(request_id, person(KAVYA))
    monkeypatch.setenv("HRMS_TODAY", "2026-03-17")  # the leave has started
    page = log_in_as(SANA).post(f"/leave/{request_id}/cancel", data={"back": "/team/leave"}).text
    assert "Team leave" in page and "Leave request cancelled." in page
    assert status_of(request_id) == "cancelled"
