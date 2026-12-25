"""Pure leave rules: no database and no web code.

Every input is passed in as a plain value, so each rule can be tested on its
own and the same rules serve the apply form, the live preview and approvals.
"""

from dataclasses import dataclass
from datetime import date, timedelta

LEAVE_TYPES = ("casual", "sick")
CASUAL_PER_YEAR = 12  # credited 1 day on the 1st of each month
SICK_PER_YEAR = 8  # credited in full on 1 January
WEEKEND = (5, 6)  # date.weekday() numbers for Saturday and Sunday
ACTIVE_STATUSES = ("pending", "approved")  # requests that use up balance


class LeaveRuleError(ValueError):
    """A request breaks a leave rule. The message is shown to the user as-is."""


class NotAllowed(Exception):
    """The user has no right to act on this request at all (answered with 403)."""


@dataclass(frozen=True)
class Balance:
    """One leave type's numbers for the current year."""

    leave_type: str
    credited: int
    approved: int
    pending: int

    @property
    def available(self) -> int:
        """Days that can still be requested: pending requests reserve their days."""
        return self.credited - self.approved - self.pending


def format_date(day: date) -> str:
    """Write a date the way messages show it, e.g. 'Thu 24 Dec 2026'."""
    return f"{day:%a} {day.day} {day:%b %Y}"


def days_text(count: int) -> str:
    """Write a number of days with the right word: '1 day', '3 days'."""
    return f"{count} day" if count == 1 else f"{count} days"


def divide_round_half_up(numerator: int, denominator: int) -> int:
    """Divide and round to the nearest whole number, with halves going up.

    Python's round() sends halves to the nearest even number (round(2.5) == 2),
    which is not what people expect, so this uses whole-number arithmetic.
    """
    return (2 * numerator + denominator) // (2 * denominator)


def require_leave_type(leave_type: str) -> None:
    """Refuse anything other than the two leave types the company has."""
    if leave_type not in LEAVE_TYPES:
        raise LeaveRuleError("Choose casual or sick leave.")


def working_days(start: date, end: date, holidays: set[date]) -> int:
    """Count the days from start to end (inclusive) that are neither weekend nor holiday.

    A holiday that falls on a weekend is simply a weekend day, so it is never
    subtracted twice.
    """
    total_days = (end - start).days + 1
    return sum(
        1
        for offset in range(total_days)
        if (day := start + timedelta(days=offset)).weekday() not in WEEKEND and day not in holidays
    )


def first_credited_month(join_date: date, year: int) -> int:
    """Return the first month of `year` that earns leave: the joining month, or January.

    The joining month counts as a full month, whatever day the person joined.
    """
    return join_date.month if join_date.year == year else 1


def credited(leave_type: str, join_date: date, on_date: date) -> int:
    """Return how many days of this leave type have been credited this year by on_date.

    Casual: 1 day on the 1st of each month from the first credited month.
    Sick: 8 days on 1 January; a mid-year joiner gets 8 x months left
    (counting the joining month) / 12, rounded half up. Each year starts again
    from zero, so nothing carries forward.
    """
    require_leave_type(leave_type)
    if join_date > on_date:
        return 0
    first_month = first_credited_month(join_date, on_date.year)
    if leave_type == "casual":
        return on_date.month - first_month + 1
    months_left = 12 - first_month + 1
    return divide_round_half_up(SICK_PER_YEAR * months_left, 12)


def build_balance(leave_type: str, join_date: date, today: date,
                  requests: list[tuple[str, date, int, str]]) -> Balance:
    """Work out one leave type's balance from the person's requests.

    requests are (leave_type, start_date, days, status) for their pending and
    approved requests. Only requests in today's year count, which is what
    makes every 1 January start fresh with no carry-forward.
    """
    this_year = [(days, status) for kind, start, days, status in requests
                 if kind == leave_type and start.year == today.year]
    return Balance(
        leave_type=leave_type,
        credited=credited(leave_type, join_date, today),
        approved=sum(days for days, status in this_year if status == "approved"),
        pending=sum(days for days, status in this_year if status == "pending"),
    )


def clean_text_field(text: str, label: str, *, required: bool, max_length: int = 500) -> str | None:
    """Trim a free-text field (reason, decision note) and check its length.

    Returns None for an optional field left empty.
    """
    cleaned = text.strip()
    if not cleaned:
        if required:
            raise LeaveRuleError(f"Give a short {label}.")
        return None
    if len(cleaned) > max_length:
        raise LeaveRuleError(f"The {label} must be {max_length} characters or fewer "
                             f"(it has {len(cleaned)}).")
    return cleaned


def overlaps(start: date, end: date, other_start: date, other_end: date) -> bool:
    """Tell whether two date ranges share at least one day."""
    return start <= other_end and other_start <= end


def check_request(leave_type: str, start: date, end: date, *, today: date, join_date: date,
                  holidays: set[date], other_requests: list[tuple[date, date]],
                  available: int) -> int:
    """Check a new leave request against every rule and return its working days.

    other_requests are the person's pending and approved requests of either
    type; available is the balance left for this leave type. Raises
    LeaveRuleError with a message that states the numbers.
    """
    require_leave_type(leave_type)
    if end < start:
        raise LeaveRuleError(f"The end date ({format_date(end)}) is before the start date "
                             f"({format_date(start)}).")
    if start.year != today.year or end.year != today.year:
        raise LeaveRuleError(f"Leave must be within {today.year}, the current year.")
    if start < join_date:
        raise LeaveRuleError(f"Leave cannot start before your joining date ({format_date(join_date)}).")
    days = working_days(start, end, holidays)
    if days == 0:
        raise LeaveRuleError("These dates have no working days: they are all weekends or holidays.")
    for other_start, other_end in other_requests:
        if overlaps(start, end, other_start, other_end):
            raise LeaveRuleError(f"These dates overlap another pending or approved request "
                                 f"({format_date(other_start)} to {format_date(other_end)}).")
    if days > available:
        raise LeaveRuleError(f"This request needs {days_text(days)} of {leave_type} leave, "
                             f"but only {days_text(max(available, 0))} available.")
    return days


def check_decide(decider_id: int, decider_role: str, owner_id: int, owner_manager_id: int | None) -> None:
    """Refuse to let someone approve or reject a request they have no right to decide.

    Nobody decides their own leave. A person decides for their direct reports;
    HR decides for anyone else.
    """
    if decider_id == owner_id:
        raise NotAllowed("You cannot approve or reject your own leave.")
    if owner_manager_id == decider_id or decider_role == "hr_admin":
        return
    raise NotAllowed("You can only decide leave for your direct reports.")


def check_cancel(user_id: int, user_role: str, owner_id: int, status: str,
                 start: date, today: date) -> None:
    """Refuse a cancellation the rules do not allow.

    The owner can cancel pending leave at any time and approved leave only
    before it starts. HR can cancel any pending or approved request.
    """
    is_hr = user_role == "hr_admin"
    if user_id != owner_id and not is_hr:
        raise NotAllowed("You can only cancel your own leave.")
    if status not in ACTIVE_STATUSES:
        raise LeaveRuleError(f"This request is already {status}.")
    if status == "approved" and start <= today and not is_hr:
        raise LeaveRuleError(f"Approved leave can only be cancelled before it starts "
                             f"({format_date(start)}).")


def can_cancel(user_id: int, user_role: str, owner_id: int, status: str,
               start: date, today: date) -> bool:
    """Tell a page whether to show a Cancel button, using the same rule as check_cancel."""
    try:
        check_cancel(user_id, user_role, owner_id, status, start, today)
    except (LeaveRuleError, NotAllowed):
        return False
    return True
