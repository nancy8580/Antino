"""Tests for the My leave page: balances, apply form, preview, history, cancel."""

import pytest

from app import db

RITU = "ritu.saxena@northwind.example"
NIKHIL = "nikhil.agarwal@northwind.example"  # same team as Ritu


@pytest.fixture(autouse=True)
def december(monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-12-20")


def apply_form(client, start="2026-12-24", end="2026-12-28", leave_type="casual", reason="Family visit"):
    return client.post("/leave/apply", data={"leave_type": leave_type, "start_date": start,
                                             "end_date": end, "reason": reason}, follow_redirects=False)


def ritu_requests():
    return db.fetch_all("SELECT r.* FROM leave_requests r JOIN employees e ON e.id = r.employee_id"
                        " WHERE e.email = ?", (RITU,))


def test_my_leave_needs_login(client):
    response = client.get("/leave", follow_redirects=False)
    assert response.headers["location"] == "/login"


def test_my_leave_shows_balances_and_holidays(log_in_as):
    page = log_in_as(RITU).get("/leave").text
    assert "Casual leave" in page and "Sick leave" in page
    assert "Credited so far in 2026: 12" in page
    assert "Fri 25 Dec 2026</strong> &ndash; Christmas Day" in page


def test_apply_succeeds_and_appears_in_history(log_in_as):
    client = log_in_as(RITU)
    response = apply_form(client)
    assert response.status_code == 303
    page = client.get("/leave").text
    assert "Your casual leave request for 2 days was sent for approval." in page
    assert "Thu 24 Dec 2026 &ndash; Mon 28 Dec 2026" in page
    assert "Pending" in page


def test_failed_form_keeps_what_the_user_typed(log_in_as):
    client = log_in_as(RITU)
    # Use 4 of the 8 sick days first, then ask for 10 more.
    assert apply_form(client, start="2026-12-21", end="2026-12-24", leave_type="sick").status_code == 303
    response = apply_form(client, start="2026-11-02", end="2026-11-13", leave_type="sick",
                          reason="Surgery recovery")
    assert response.status_code == 400
    assert "This request needs 10 days of sick leave, but only 4 days available." in response.text
    assert 'value="2026-11-02"' in response.text
    assert 'value="2026-11-13"' in response.text
    assert '<option value="sick" selected>' in response.text
    assert "Surgery recovery</textarea>" in response.text


def test_invalid_date_gets_a_clear_message(log_in_as):
    response = apply_form(log_in_as(RITU), start="not-a-date")
    assert response.status_code == 400
    assert "Enter a valid start date." in response.text


def test_missing_reason_gets_a_clear_message(log_in_as):
    response = apply_form(log_in_as(RITU), reason="  ")
    assert "Reason is required." in response.text


def test_preview_shows_the_day_count_before_sending(log_in_as):
    client = log_in_as(RITU)
    result = client.get("/leave/preview", params={"leave_type": "casual", "start_date": "2026-12-24",
                                                  "end_date": "2026-12-28"}).json()
    assert result == {"ok": True, "message": "This request will use 2 days of casual leave."}
    assert ritu_requests() == []


def test_preview_shows_the_problem_before_sending(log_in_as):
    result = log_in_as(RITU).get("/leave/preview", params={
        "leave_type": "casual", "start_date": "2026-12-26", "end_date": "2026-12-27"}).json()
    assert result == {"ok": False,
                      "message": "These dates have no working days: they are all weekends or holidays."}


def test_cancel_own_pending_request_from_the_page(log_in_as):
    client = log_in_as(RITU)
    apply_form(client)
    request_id = ritu_requests()[0]["id"]
    page = client.post(f"/leave/{request_id}/cancel", data={"back": "/leave"}).text
    assert "Leave request cancelled. Its days are available again." in page
    assert ritu_requests()[0]["status"] == "cancelled"


def test_cannot_cancel_someone_elses_request(log_in_as):
    client = log_in_as(RITU)
    apply_form(client)
    request_id = ritu_requests()[0]["id"]
    client.post("/logout")
    log_in_as(NIKHIL)
    response = client.post(f"/leave/{request_id}/cancel")
    assert response.status_code == 403
    assert "You can only cancel your own leave." in response.text
    assert ritu_requests()[0]["status"] == "pending"


def test_cancel_back_link_cannot_point_to_another_site(log_in_as):
    client = log_in_as(RITU)
    apply_form(client)
    request_id = ritu_requests()[0]["id"]
    response = client.post(f"/leave/{request_id}/cancel", data={"back": "https://evil.example"},
                           follow_redirects=False)
    assert response.headers["location"] == "/leave"


def test_unknown_page_shows_friendly_404(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert "We could not find that page" in response.text
