"""Tests for the leave service, against a copy of the seeded sample database."""

import threading
import time
from datetime import date

import pytest

from app import db, leave_rules, leave_service
from app.exceptions import RuleError
from app.leave_rules import LeaveRuleError, NotAllowed

pytestmark = pytest.mark.usefixtures("seeded_db")


def person(code: str):
    return db.fetch_one("SELECT * FROM employees WHERE employee_code = ?", (code,))


def balance_of(code: str, leave_type: str):
    return next(b for b in leave_service.balances(person(code)["id"]) if b.leave_type == leave_type)


def apply(code: str, start: str, end: str, leave_type: str = "casual") -> int:
    return leave_service.apply(person(code)["id"], leave_type, date.fromisoformat(start),
                               date.fromisoformat(end), "personal")


def latest_request_id(code: str) -> int:
    return db.fetch_one("SELECT MAX(id) AS id FROM leave_requests WHERE employee_id = ?",
                        (person(code)["id"],))["id"]


def status_of(request_id: int) -> str:
    return db.fetch_one("SELECT status FROM leave_requests WHERE id = ?", (request_id,))["status"]


RITU, KAVYA, ARJUN, SANA, MEERA = "NW019", "NW002", "NW001", "NW005", "NW004"  # Ritu reports to Kavya


@pytest.fixture
def today(monkeypatch):
    """Set the app's idea of today for one test."""
    def set_today(value: str) -> None:
        monkeypatch.setenv("HRMS_TODAY", value)
    return set_today


def test_christmas_week_request_costs_two_days_and_is_pending(today):
    today("2026-12-20")
    assert apply(RITU, "2026-12-24", "2026-12-28") == 2
    request = db.fetch_one("SELECT * FROM leave_requests WHERE id = ?", (latest_request_id(RITU),))
    assert (request["status"], request["days"], request["reason"]) == ("pending", 2, "personal")


def test_exact_balance_allowed_and_one_more_refused(today):
    today("2026-03-10")  # 3 casual days credited (Jan, Feb, Mar)
    assert apply(RITU, "2026-03-16", "2026-03-18") == 3
    with pytest.raises(LeaveRuleError, match="needs 1 day of casual leave, but only 0 days available"):
        apply(RITU, "2026-03-20", "2026-03-20")


def test_pending_request_reserves_balance(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-17")
    balance = balance_of(RITU, "casual")
    assert (balance.credited, balance.pending, balance.available) == (3, 2, 1)
    with pytest.raises(LeaveRuleError, match="needs 2 days of casual leave, but only 1 day available"):
        apply(RITU, "2026-03-19", "2026-03-20")


def test_approve_moves_days_from_pending_to_approved(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-17")
    leave_service.approve(latest_request_id(RITU), person(KAVYA), "Enjoy")
    balance = balance_of(RITU, "casual")
    assert (balance.approved, balance.pending, balance.available) == (2, 0, 1)
    request = db.fetch_one("SELECT * FROM leave_requests WHERE id = ?", (latest_request_id(RITU),))
    assert request["decided_by"] == person(KAVYA)["id"]
    assert request["decision_note"] == "Enjoy"


def test_reject_returns_the_days(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-18")
    leave_service.reject(latest_request_id(RITU), person(KAVYA))
    assert balance_of(RITU, "casual").available == 3


def test_cancel_returns_the_days(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-18")
    leave_service.cancel(latest_request_id(RITU), person(RITU))
    assert balance_of(RITU, "casual").available == 3
    assert status_of(latest_request_id(RITU)) == "cancelled"


def test_only_pending_requests_can_be_decided(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-16")
    request_id = latest_request_id(RITU)
    leave_service.approve(request_id, person(KAVYA))
    with pytest.raises(LeaveRuleError, match="already approved"):
        leave_service.reject(request_id, person(KAVYA))
    with pytest.raises(LeaveRuleError, match="already approved"):
        leave_service.approve(request_id, person(KAVYA))


def test_overlap_is_refused_across_leave_types(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-17", "casual")
    with pytest.raises(LeaveRuleError, match="overlap another pending or approved request"):
        apply(RITU, "2026-03-17", "2026-03-17", "sick")


def test_cancelled_request_no_longer_blocks_its_dates(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-17")
    leave_service.cancel(latest_request_id(RITU), person(RITU))
    assert apply(RITU, "2026-03-16", "2026-03-17", "sick") == 2


def test_mid_year_joiners_get_pro_rated_balances(today):
    today("2026-12-20")
    aisha, zoya = "NW025", "NW033"  # joined 15 Jun 2026 and 1 Sep 2026
    assert (balance_of(aisha, "casual").credited, balance_of(aisha, "sick").credited) == (7, 5)
    assert (balance_of(zoya, "casual").credited, balance_of(zoya, "sick").credited) == (4, 3)


def test_january_resets_balances_with_no_carry_forward(today):
    today("2026-12-10")
    apply(RITU, "2026-12-14", "2026-12-15", "sick")
    leave_service.approve(latest_request_id(RITU), person(KAVYA))
    assert balance_of(RITU, "sick").available == 6
    today("2027-01-05")
    casual, sick = balance_of(RITU, "casual"), balance_of(RITU, "sick")
    assert (casual.credited, casual.available) == (1, 1)
    assert (sick.credited, sick.approved, sick.available) == (8, 0, 8)


def test_manager_cannot_decide_another_teams_leave(today):
    today("2026-03-10")
    apply(RITU, "2026-03-16", "2026-03-16")
    with pytest.raises(NotAllowed, match="direct reports"):
        leave_service.approve(latest_request_id(RITU), person(ARJUN))
    assert status_of(latest_request_id(RITU)) == "pending"


def test_nobody_approves_their_own_leave(today):
    today("2026-03-10")
    apply(SANA, "2026-03-16", "2026-03-16")  # the HR admin
    with pytest.raises(NotAllowed, match="your own leave"):
        leave_service.approve(latest_request_id(SANA), person(SANA))
    leave_service.approve(latest_request_id(SANA), person(MEERA))  # her own manager can
    assert status_of(latest_request_id(SANA)) == "approved"


def test_hr_decides_for_managers_who_have_no_manager(today):
    today("2026-03-10")
    apply(KAVYA, "2026-03-16", "2026-03-16")
    leave_service.approve(latest_request_id(KAVYA), person(SANA))
    assert status_of(latest_request_id(KAVYA)) == "approved"


def test_approved_leave_cancellable_by_owner_only_before_it_starts(today):
    today("2026-03-10")
    apply(RITU, "2026-03-11", "2026-03-11")
    request_id = latest_request_id(RITU)
    leave_service.approve(request_id, person(KAVYA))
    today("2026-03-11")
    with pytest.raises(LeaveRuleError, match="only be cancelled before it starts"):
        leave_service.cancel(request_id, person(RITU))
    leave_service.cancel(request_id, person(SANA))  # HR can
    assert status_of(request_id) == "cancelled"


def test_reason_is_required(today):
    today("2026-03-10")
    with pytest.raises(RuleError, match="Reason is required."):
        leave_service.apply(person(RITU)["id"], "casual", date(2026, 3, 16), date(2026, 3, 16), "  ")


def test_preview_counts_days_without_saving(today):
    today("2026-12-20")
    days = leave_service.preview(person(RITU)["id"], "casual", date(2026, 12, 24), date(2026, 12, 28))
    assert days == 2
    assert leave_service.my_requests(person(RITU)["id"]) == []


def test_team_requests_show_pending_first_and_only_direct_reports(today):
    today("2026-03-10")
    apply(RITU, "2026-03-02", "2026-03-02")
    leave_service.approve(latest_request_id(RITU), person(KAVYA))
    apply(RITU, "2026-03-16", "2026-03-16")
    apply(ARJUN, "2026-03-16", "2026-03-16")  # not Kavya's report
    rows = leave_service.team_requests(person(KAVYA))
    assert [(row["employee_code"], row["status"]) for row in rows] == [(RITU, "pending"), (RITU, "approved")]
    hr_rows = leave_service.team_requests(person(SANA))
    assert {row["employee_code"] for row in hr_rows} == {RITU, ARJUN}


def test_two_simultaneous_requests_cannot_overspend(today, monkeypatch):
    """Both requests fit the balance alone (2 of 3 days) but not together.

    check_request is slowed down so that, without BEGIN IMMEDIATE, both threads
    would read the old balance before either saved, and both would succeed.
    """
    today("2026-03-10")
    real_check = leave_rules.check_request

    def slow_check(*args, **kwargs):
        days = real_check(*args, **kwargs)
        time.sleep(0.3)
        return days

    monkeypatch.setattr(leave_rules, "check_request", slow_check)
    start_together = threading.Barrier(2)
    results: list[str] = []

    def request(start: str, end: str) -> None:
        start_together.wait()
        try:
            apply(RITU, start, end)
            results.append("saved")
        except LeaveRuleError as error:
            results.append(str(error))

    threads = [threading.Thread(target=request, args=("2026-03-16", "2026-03-17")),
               threading.Thread(target=request, args=("2026-03-19", "2026-03-20"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["This request needs 2 days of casual leave, but only 1 day available.",
                               "saved"]
    assert balance_of(RITU, "casual").pending == 2
