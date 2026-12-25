"""Pure attendance rules: no database and no web code.

Who may mark which day, which marks are refused, and how each calendar day is
described. Every input is a plain value so each rule can be tested alone.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import date

from app.exceptions import NotAllowed, RuleError
from app.leave_rules import WEEKEND, format_date

STATUSES = ("present", "half_day", "absent")
STATUS_LABELS = {"present": "Present", "half_day": "Half-day", "absent": "Absent"}

# Every way a calendar day can be described, in the order the totals are shown.
DAY_KINDS = ("present", "half_day", "absent", "leave", "not_marked", "holiday", "weekend",
             "future", "before_joining")
DAY_LABELS = STATUS_LABELS | {"leave": "On leave", "not_marked": "Not marked", "holiday": "Holiday",
                              "weekend": "Weekend", "future": "", "before_joining": "Not joined"}


def is_weekend(day: date) -> bool:
    """Saturday and Sunday are the weekend (decision 18a)."""
    return day.weekday() in WEEKEND


def check_marker(marker_id: int, marker_role: str, employee_id: int, day: date, today: date) -> None:
    """Refuse a mark from someone who may not make it.

    HR may mark anyone on any day; everyone else only themselves, and only today.
    """
    if marker_role == "hr_admin":
        return
    if marker_id != employee_id:
        raise NotAllowed("You can only mark your own attendance.")
    if day != today:
        raise RuleError("You can only mark today's attendance. Ask HR to correct another day.")


def check_mark(status: str, day: date, *, today: date, join_date: date, holiday_name: str | None,
               leave_type: str | None) -> None:
    """Refuse a mark that breaks a rule; the message says which and why.

    leave_type is the type of approved leave covering this day, or None.
    """
    if status not in STATUSES:
        raise RuleError("Choose present, half-day or absent.")
    if day > today:
        raise RuleError(f"{format_date(day)} is in the future; attendance can only be marked up to today.")
    if day < join_date:
        raise RuleError(f"{format_date(day)} is before the joining date ({format_date(join_date)}).")
    if leave_type and not holiday_name and not is_weekend(day):
        raise RuleError(f"{format_date(day)} is approved {leave_type} leave, so it cannot be marked. "
                        f"Cancel the leave first if they worked that day.")
    if status == "absent" and holiday_name:
        raise RuleError(f"Nobody can be marked absent on a holiday ({holiday_name}).")
    if status == "absent" and is_weekend(day):
        raise RuleError("Nobody can be marked absent on a weekend.")


def classify_day(day: date, *, today: date, join_date: date, mark: str | None,
                 holiday_name: str | None, leave_type: str | None) -> str:
    """Describe one calendar day with one of DAY_KINDS.

    The order matters: leave covers working days only (decision 18a), and a
    mark on a weekend or holiday means the person worked that day, so it is
    shown instead of "weekend" or "holiday".
    """
    off_day = holiday_name is not None or is_weekend(day)
    if day < join_date:
        return "before_joining"
    if leave_type and not off_day:
        return "leave"
    if mark:
        return mark
    if holiday_name:
        return "holiday"
    if is_weekend(day):
        return "weekend"
    if day > today:
        return "future"
    return "not_marked"


def month_totals(kinds: Iterable[str]) -> dict[str, int]:
    """Count each kind of day, keeping every kind (zero included) in display order."""
    counts = Counter(kinds)
    return {kind: counts[kind] for kind in DAY_KINDS if kind not in ("future", "before_joining")}


def days_worked(totals: dict[str, int]) -> float:
    """Present days count as one, half-days as a half."""
    return totals["present"] + totals["half_day"] / 2
