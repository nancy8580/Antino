"""Tests for the pure attendance rules."""

from datetime import date

import pytest

from app.attendance_rules import (
    check_mark, check_marker, classify_day, days_worked, month_totals,
)
from app.exceptions import NotAllowed, RuleError

TODAY = date(2026, 3, 10)          # a Tuesday
JOINED = date(2025, 1, 6)
SATURDAY = date(2026, 3, 7)
GOOD_FRIDAY = date(2026, 4, 3)


def mark_ok(status: str = "present", day: date = TODAY, **changes) -> None:
    options = {"today": TODAY, "join_date": JOINED, "holiday_name": None, "leave_type": None} | changes
    check_mark(status, day, **options)


# --- who may mark -------------------------------------------------------------------

def test_employee_may_mark_themselves_today():
    check_marker(7, "employee", 7, TODAY, TODAY)


def test_employee_cannot_mark_someone_else():
    with pytest.raises(NotAllowed, match="only mark your own attendance"):
        check_marker(7, "manager", 8, TODAY, TODAY)


def test_employee_cannot_mark_another_day():
    with pytest.raises(RuleError, match="only mark today's attendance"):
        check_marker(7, "employee", 7, date(2026, 3, 9), TODAY)


def test_hr_may_mark_anyone_on_a_past_day():
    check_marker(5, "hr_admin", 8, date(2026, 2, 2), TODAY)


# --- which marks are refused -----------------------------------------------------------

@pytest.mark.parametrize("status", ["present", "half_day", "absent"])
def test_the_three_statuses_are_accepted(status):
    mark_ok(status)


def test_unknown_status_is_refused():
    with pytest.raises(RuleError, match="Choose present, half-day or absent."):
        mark_ok("late")


def test_future_date_is_refused():
    with pytest.raises(RuleError, match="Wed 11 Mar 2026 is in the future"):
        mark_ok(day=date(2026, 3, 11))


def test_date_before_joining_is_refused():
    with pytest.raises(RuleError, match=r"before the joining date \(Mon 2 Mar 2026\)"):
        mark_ok(day=date(2026, 2, 27), join_date=date(2026, 3, 2))


def test_absent_on_a_weekend_is_refused_but_present_is_allowed():
    with pytest.raises(RuleError, match="absent on a weekend"):
        mark_ok("absent", SATURDAY)
    mark_ok("present", SATURDAY)


def test_absent_on_a_holiday_is_refused():
    with pytest.raises(RuleError, match=r"absent on a holiday \(Good Friday\)"):
        mark_ok("absent", GOOD_FRIDAY, today=date(2026, 4, 6), holiday_name="Good Friday")


def test_approved_leave_cannot_be_overwritten():
    with pytest.raises(RuleError, match="approved sick leave, so it cannot be marked"):
        mark_ok("present", leave_type="sick")


def test_weekend_inside_a_leave_range_can_still_be_marked_present():
    mark_ok("present", SATURDAY, leave_type="casual")


# --- describing calendar days --------------------------------------------------------------

def kind(day: date, **changes) -> str:
    options = {"today": TODAY, "join_date": JOINED, "mark": None, "holiday_name": None,
               "leave_type": None} | changes
    return classify_day(day, **options)


@pytest.mark.parametrize("day, changes, expected", [
    (TODAY, {}, "not_marked"),
    (TODAY, {"mark": "half_day"}, "half_day"),
    (TODAY, {"leave_type": "casual"}, "leave"),
    (TODAY, {"leave_type": "casual", "mark": "present"}, "leave"),  # leave approved after a mark
    (SATURDAY, {}, "weekend"),
    (SATURDAY, {"leave_type": "casual"}, "weekend"),                 # leave does not cost weekends
    (SATURDAY, {"mark": "present"}, "present"),                      # worked on a weekend
    (GOOD_FRIDAY, {"holiday_name": "Good Friday"}, "holiday"),
    (date(2026, 3, 11), {}, "future"),
    (TODAY, {"join_date": date(2026, 3, 11)}, "before_joining"),
])
def test_each_day_gets_the_right_description(day, changes, expected):
    assert kind(day, **changes) == expected


def test_month_totals_count_every_kind_and_skip_future_days():
    totals = month_totals(["present", "present", "half_day", "weekend", "leave", "future", "future"])
    assert totals == {"present": 2, "half_day": 1, "absent": 0, "leave": 1, "not_marked": 0,
                      "holiday": 0, "weekend": 1}
    assert days_worked(totals) == 2.5
