"""Attendance pages: the monthly calendar, marking a day, and HR's day sheet."""

import sqlite3
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import attendance_rules, config
from app.exceptions import NotAllowed, RuleError
from app.flash import flash, pop_flash
from app.security import current_user, require_role
from app.services import attendance, employees
from app.templating import templates
from app.validation import parse_form_date

router = APIRouter()
hr_only = require_role("hr_admin")


def parse_month(text: str, today: date) -> date:
    """Read a YYYY-MM month from the address bar; anything else means the current month."""
    try:
        year, month = (int(part) for part in text.split("-"))
        return date(year, month, 1)
    except ValueError:
        return today.replace(day=1)


def neighbour_months(first: date) -> tuple[str, str]:
    """Return the previous and next month as YYYY-MM, for the arrows above the calendar."""
    previous = date(first.year - 1, 12, 1) if first.month == 1 else first.replace(month=first.month - 1)
    following = date(first.year + 1, 1, 1) if first.month == 12 else first.replace(month=first.month + 1)
    return previous.strftime("%Y-%m"), following.strftime("%Y-%m")


def visible_employee(user: sqlite3.Row, employee_id: int) -> sqlite3.Row:
    """Return whose calendar to show; non-HR users get the same 403 for any id but their own."""
    employee = employees.find_by_id(employee_id) if user["role"] == "hr_admin" or employee_id == user["id"] else None
    if employee is None:
        raise NotAllowed("You can only open your own attendance.")
    return employee


@router.get("/attendance")
def my_attendance(user: sqlite3.Row = Depends(current_user)) -> RedirectResponse:
    """Send the user to their own calendar."""
    return RedirectResponse(f"/attendance/{user['id']}", status_code=303)


@router.get("/attendance/day", response_class=HTMLResponse)
def day_sheet_page(request: Request, user: sqlite3.Row = Depends(hr_only), day: str = "") -> HTMLResponse:
    """HR: everyone's status for one day, as one form."""
    today = config.today()
    try:
        chosen = parse_form_date(day, "sheet") if day else today
    except RuleError:
        chosen = today
    chosen = min(chosen, today)
    context = {"user": user, "flash": pop_flash(request), "day": chosen, "today": today,
               "rows": attendance.day_sheet(chosen), "day_labels": attendance_rules.DAY_LABELS,
               "status_labels": attendance_rules.STATUS_LABELS}
    return templates.TemplateResponse(request, "attendance_day.html", context)


@router.post("/attendance/day")
def save_day_sheet(request: Request, user: sqlite3.Row = Depends(hr_only),
                   day: Annotated[str, Form()] = "",
                   employee_id: Annotated[list[int] | None, Form()] = None,
                   status: Annotated[list[str] | None, Form()] = None) -> RedirectResponse:
    """HR: save the day sheet. Rows left on "No change" are skipped; refused rows are listed."""
    try:
        chosen = parse_form_date(day, "sheet")
    except RuleError as error:
        flash(request, str(error), "error")
        return RedirectResponse("/attendance/day", status_code=303)
    statuses = {person: choice for person, choice in zip(employee_id or [], status or []) if choice}
    saved, problems = attendance.mark_many(chosen, statuses, user)
    message = f"Saved {saved} mark(s)."
    if problems:
        message += " Not saved: " + " ".join(problems)
    flash(request, message, "error" if problems else "success")
    return RedirectResponse(f"/attendance/day?day={chosen.isoformat()}", status_code=303)


@router.get("/attendance/{employee_id}", response_class=HTMLResponse)
def calendar_page(request: Request, employee_id: int, user: sqlite3.Row = Depends(current_user),
                  month: str = "") -> HTMLResponse:
    """Show one person's month with a total for each kind of day."""
    employee = visible_employee(user, employee_id)
    today = config.today()
    first = parse_month(month, today)
    weeks = attendance.month_calendar(employee, first.year, first.month)
    totals = attendance_rules.month_totals(day.kind for week in weeks for day in week if day.in_month)
    previous, following = neighbour_months(first)
    context = {
        "user": user, "flash": pop_flash(request), "employee": employee, "first": first,
        "weeks": weeks, "totals": totals, "worked": attendance_rules.days_worked(totals),
        "previous": previous, "following": following, "today": today,
        "is_hr": user["role"] == "hr_admin", "is_self": user["id"] == employee["id"],
        "day_labels": attendance_rules.DAY_LABELS, "status_labels": attendance_rules.STATUS_LABELS,
    }
    return templates.TemplateResponse(request, "attendance_calendar.html", context)


@router.post("/attendance/{employee_id}/mark")
def mark_day(request: Request, employee_id: int, user: sqlite3.Row = Depends(current_user),
             day: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "") -> RedirectResponse:
    """Mark one day: anyone for themselves today, HR for anyone on any past day."""
    try:
        chosen = parse_form_date(day, "attendance")
        attendance.mark(employee_id, chosen, status, user)
        flash(request, f"Marked {attendance_rules.STATUS_LABELS[status]} for {chosen.strftime('%d %b %Y')}.")
    except RuleError as error:
        flash(request, str(error), "error")
    return RedirectResponse(f"/attendance/{employee_id}", status_code=303)
