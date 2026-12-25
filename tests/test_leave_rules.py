"""Tests for the pure leave rules. No database: every input is a plain value."""

from datetime import date

import pytest

from app.leave_rules import (
    Balance, LeaveRuleError, NotAllowed, build_balance, can_cancel, check_cancel, check_decide,
    check_request, clean_text_field, credited, divide_round_half_up, overlaps, working_days,
)

CHRISTMAS_2026 = date(2026, 12, 25)
HOLIDAYS_2026 = {date(2026, 1, 26), date(2026, 8, 15), CHRISTMAS_2026}
LONG_SERVING = date(2020, 1, 15)


def check(start, end, *, leave_type="casual", today=date(2026, 12, 20), join_date=LONG_SERVING,
          other_requests=(), available=12) -> int:
    """check_request with sensible defaults, so each test states only what matters."""
    return check_request(leave_type, start, end, today=today, join_date=join_date,
                         holidays=HOLIDAYS_2026, other_requests=list(other_requests),
                         available=available)


# --- working_days ------------------------------------------------------------

def test_christmas_and_weekend_are_not_counted():
    # Thu 24, Fri 25 (Christmas), Sat 26, Sun 27, Mon 28 -> only Thu and Mon count.
    assert working_days(date(2026, 12, 24), date(2026, 12, 28), HOLIDAYS_2026) == 2


def test_holiday_on_a_weekend_is_not_subtracted_twice():
    # Independence Day 2026 is Saturday 15 Aug; Mon 10 to Sun 16 Aug still has 5 working days.
    assert working_days(date(2026, 8, 10), date(2026, 8, 16), HOLIDAYS_2026) == 5


def test_single_working_day_counts_one():
    assert working_days(date(2026, 3, 2), date(2026, 3, 2), set()) == 1


def test_weekend_only_range_counts_zero():
    assert working_days(date(2026, 3, 7), date(2026, 3, 8), set()) == 0


# --- rounding ------------------------------------------------------------------

def test_round_half_up_differs_from_pythons_round():
    assert round(2.5) == 2  # why we do not use round()
    assert divide_round_half_up(5, 2) == 3
    assert divide_round_half_up(14, 3) == 5  # 4.67 -> 5
    assert divide_round_half_up(13, 3) == 4  # 4.33 -> 4


# --- credited -------------------------------------------------------------------

@pytest.mark.parametrize("on_date, expected", [
    (date(2026, 1, 1), 1),
    (date(2026, 1, 31), 1),
    (date(2026, 2, 1), 2),
    (date(2026, 12, 31), 12),
])
def test_casual_is_credited_one_day_each_month(on_date, expected):
    assert credited("casual", LONG_SERVING, on_date) == expected


def test_sick_is_all_credited_on_1_january():
    assert credited("sick", LONG_SERVING, date(2026, 1, 1)) == 8


def test_mid_year_joiner_casual_counts_the_joining_month_in_full():
    joined = date(2026, 6, 15)
    assert credited("casual", joined, date(2026, 6, 15)) == 1
    assert credited("casual", joined, date(2026, 12, 20)) == 7


@pytest.mark.parametrize("join_date, expected", [
    (date(2026, 1, 20), 8),   # 12 months
    (date(2026, 6, 15), 5),   # 7 months: 4.67 -> 5
    (date(2026, 7, 1), 4),    # 6 months: exactly 4
    (date(2026, 9, 1), 3),    # 4 months: 2.67 -> 3
    (date(2026, 12, 1), 1),   # 1 month: 0.67 -> 1
])
def test_mid_year_joiner_sick_is_pro_rated_and_rounded(join_date, expected):
    assert credited("sick", join_date, date(2026, 12, 20)) == expected


def test_nothing_is_credited_before_joining():
    assert credited("casual", date(2026, 9, 1), date(2026, 8, 31)) == 0
    assert credited("sick", date(2026, 9, 1), date(2026, 8, 31)) == 0


def test_january_starts_a_new_year_with_no_carry_forward():
    # A mid-2026 joiner gets the full allowance pattern from January 2027.
    joined = date(2026, 9, 1)
    assert credited("casual", joined, date(2027, 1, 4)) == 1
    assert credited("sick", joined, date(2027, 1, 4)) == 8


# --- overlaps -------------------------------------------------------------------

def test_ranges_sharing_a_day_overlap():
    assert overlaps(date(2026, 3, 2), date(2026, 3, 4), date(2026, 3, 4), date(2026, 3, 6))


def test_back_to_back_ranges_do_not_overlap():
    assert not overlaps(date(2026, 3, 2), date(2026, 3, 4), date(2026, 3, 5), date(2026, 3, 6))


# --- check_request ---------------------------------------------------------------

def test_request_returns_its_working_days():
    assert check(date(2026, 12, 24), date(2026, 12, 28)) == 2


def test_exact_balance_is_allowed():
    assert check(date(2026, 3, 2), date(2026, 3, 4), available=3) == 3


def test_one_day_more_than_balance_is_refused_with_the_numbers():
    with pytest.raises(LeaveRuleError) as error:
        check(date(2026, 3, 2), date(2026, 3, 5), available=3)
    assert str(error.value) == "This request needs 4 days of casual leave, but only 3 days available."


def test_message_uses_singular_day():
    with pytest.raises(LeaveRuleError, match="needs 3 days of sick leave, but only 1 day available"):
        check(date(2026, 3, 2), date(2026, 3, 4), leave_type="sick", available=1)


def test_negative_balance_is_shown_as_zero():
    with pytest.raises(LeaveRuleError, match="but only 0 days available"):
        check(date(2026, 3, 2), date(2026, 3, 2), available=-1)


def test_end_before_start_is_refused():
    with pytest.raises(LeaveRuleError, match="before the start date"):
        check(date(2026, 3, 5), date(2026, 3, 2))


@pytest.mark.parametrize("start, end", [
    (date(2027, 1, 4), date(2027, 1, 5)),
    (date(2026, 12, 31), date(2027, 1, 1)),
    (date(2025, 12, 29), date(2025, 12, 30)),
])
def test_request_must_be_inside_the_current_year(start, end):
    with pytest.raises(LeaveRuleError, match="Leave must be within 2026, the current year."):
        check(start, end)


def test_past_dates_this_year_are_allowed():
    assert check(date(2026, 3, 2), date(2026, 3, 2), today=date(2026, 12, 20)) == 1


def test_leave_cannot_start_before_joining():
    with pytest.raises(LeaveRuleError, match=r"before your joining date \(Mon 1 Jun 2026\)"):
        check(date(2026, 5, 29), date(2026, 6, 2), join_date=date(2026, 6, 1))


def test_range_with_no_working_days_is_refused():
    with pytest.raises(LeaveRuleError, match="no working days"):
        check(date(2026, 12, 25), date(2026, 12, 27))  # Christmas, then the weekend


def test_overlap_with_another_request_is_refused():
    with pytest.raises(LeaveRuleError, match=r"overlap .* \(Wed 4 Mar 2026 to Fri 6 Mar 2026\)"):
        check(date(2026, 3, 2), date(2026, 3, 4),
              other_requests=[(date(2026, 3, 4), date(2026, 3, 6))])


def test_unknown_leave_type_is_refused():
    with pytest.raises(LeaveRuleError, match="Choose casual or sick leave."):
        check(date(2026, 3, 2), date(2026, 3, 2), leave_type="holiday")


def test_balance_available_subtracts_approved_and_pending():
    assert Balance("casual", credited=5, approved=2, pending=1).available == 2


def test_build_balance_counts_only_this_type_and_this_year():
    requests = [
        ("casual", date(2026, 3, 2), 2, "approved"),
        ("casual", date(2026, 4, 6), 1, "pending"),
        ("sick", date(2026, 3, 9), 3, "approved"),
        ("casual", date(2025, 11, 3), 4, "approved"),  # last year: does not count
    ]
    balance = build_balance("casual", LONG_SERVING, date(2026, 5, 10), requests)
    assert balance == Balance("casual", credited=5, approved=2, pending=1)
    assert balance.available == 2


def test_reason_is_required_and_trimmed():
    assert clean_text_field("  family trip  ", "reason", required=True) == "family trip"
    with pytest.raises(LeaveRuleError, match="Give a short reason."):
        clean_text_field("   ", "reason", required=True)


def test_optional_note_can_be_empty_but_not_too_long():
    assert clean_text_field("", "note", required=False) is None
    with pytest.raises(LeaveRuleError, match="500 characters or fewer"):
        clean_text_field("x" * 501, "note", required=False)


# --- who may decide -----------------------------------------------------------------

MANAGER, REPORT, OTHER_MANAGER, HR = 1, 2, 3, 4


def test_manager_can_decide_for_a_direct_report():
    check_decide(MANAGER, "manager", REPORT, owner_manager_id=MANAGER)


def test_manager_cannot_decide_for_another_team():
    with pytest.raises(NotAllowed, match="only decide leave for your direct reports"):
        check_decide(OTHER_MANAGER, "manager", REPORT, owner_manager_id=MANAGER)


def test_hr_can_decide_for_anyone_else():
    check_decide(HR, "hr_admin", REPORT, owner_manager_id=MANAGER)
    check_decide(HR, "hr_admin", MANAGER, owner_manager_id=None)


@pytest.mark.parametrize("role", ["manager", "hr_admin", "employee"])
def test_nobody_decides_their_own_leave(role):
    with pytest.raises(NotAllowed, match="your own leave"):
        check_decide(HR, role, HR, owner_manager_id=MANAGER)


# --- who may cancel -------------------------------------------------------------------

TODAY = date(2026, 3, 10)


def test_owner_can_cancel_pending_leave_even_after_it_starts():
    check_cancel(REPORT, "employee", REPORT, "pending", date(2026, 3, 2), TODAY)


def test_owner_can_cancel_approved_leave_before_it_starts():
    check_cancel(REPORT, "employee", REPORT, "approved", date(2026, 3, 11), TODAY)


def test_owner_cannot_cancel_approved_leave_once_it_has_started():
    with pytest.raises(LeaveRuleError, match="only be cancelled before it starts"):
        check_cancel(REPORT, "employee", REPORT, "approved", TODAY, TODAY)


def test_hr_can_cancel_approved_leave_that_has_started():
    check_cancel(HR, "hr_admin", REPORT, "approved", date(2026, 3, 2), TODAY)


def test_others_cannot_cancel_someone_elses_leave():
    with pytest.raises(NotAllowed):
        check_cancel(MANAGER, "manager", REPORT, "pending", date(2026, 3, 11), TODAY)


def test_rejected_or_cancelled_leave_cannot_be_cancelled():
    with pytest.raises(LeaveRuleError, match="already rejected"):
        check_cancel(HR, "hr_admin", REPORT, "rejected", date(2026, 3, 11), TODAY)


def test_can_cancel_matches_check_cancel():
    assert can_cancel(REPORT, "employee", REPORT, "approved", date(2026, 3, 11), TODAY)
    assert not can_cancel(REPORT, "employee", REPORT, "approved", TODAY, TODAY)
