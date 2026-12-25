"""My leave: balances, the apply form with a live preview, history and holidays."""

import sqlite3
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import config, leave_rules, leave_service
from app.flash import flash, pop_flash
from app.leave_rules import LeaveRuleError, days_text
from app.security import current_user
from app.templating import templates

router = APIRouter()

EMPTY_FORM = {"leave_type": "casual", "start_date": "", "end_date": "", "reason": ""}
# Pages a Cancel button may send the user back to (never an address from the form itself).
BACK_PAGES = {"/leave", "/team/leave"}


def parse_form_date(text: str, label: str) -> date:
    """Read a YYYY-MM-DD date from a form field, with a clear message if it is wrong."""
    if not text.strip():
        raise LeaveRuleError(f"Choose a {label} date.")
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise LeaveRuleError(f"Enter a valid {label} date.") from None


def history_rows(user: sqlite3.Row) -> list[tuple[sqlite3.Row, bool]]:
    """Return the user's requests, each paired with whether to show a Cancel button."""
    today = config.today()
    return [
        (row, leave_rules.can_cancel(user["id"], user["role"], row["employee_id"], row["status"],
                                     date.fromisoformat(row["start_date"]), today))
        for row in leave_service.my_requests(user["id"])
    ]


def render_my_leave(request: Request, user: sqlite3.Row, form: dict[str, str] | None = None,
                    error: str | None = None) -> HTMLResponse:
    """Show the My leave page; after a failed apply, keep what the user typed."""
    year = config.today().year
    context = {
        "user": user,
        "flash": pop_flash(request),
        "balances": leave_service.balances(user["id"]),
        "history": history_rows(user),
        "holidays": leave_service.holidays_in_year(year),
        "year": year,
        "form": form or EMPTY_FORM,
        "error": error,
    }
    return templates.TemplateResponse(request, "my_leave.html", context, status_code=400 if error else 200)


@router.get("/leave", response_class=HTMLResponse)
def my_leave(request: Request, user: sqlite3.Row = Depends(current_user)) -> HTMLResponse:
    """Show the signed-in user's leave page."""
    return render_my_leave(request, user)


@router.post("/leave/apply")
def apply_leave(request: Request, user: sqlite3.Row = Depends(current_user),
                leave_type: Annotated[str, Form()] = "", start_date: Annotated[str, Form()] = "",
                end_date: Annotated[str, Form()] = "", reason: Annotated[str, Form()] = "") -> Response:
    """Submit a leave request; on a problem, show the page again with the message."""
    form = {"leave_type": leave_type, "start_date": start_date, "end_date": end_date, "reason": reason}
    try:
        start = parse_form_date(start_date, "start")
        end = parse_form_date(end_date, "end")
        days = leave_service.apply(user["id"], leave_type, start, end, reason)
    except LeaveRuleError as error:
        return render_my_leave(request, user, form, str(error))
    flash(request, f"Your {leave_type} leave request for {days_text(days)} was sent for approval.")
    return RedirectResponse("/leave", status_code=303)


@router.get("/leave/preview")
def preview_leave(user: sqlite3.Row = Depends(current_user), leave_type: str = "",
                  start_date: str = "", end_date: str = "") -> dict[str, object]:
    """Tell the apply form how many days a request would use, or what is wrong, before sending."""
    try:
        start = parse_form_date(start_date, "start")
        end = parse_form_date(end_date, "end")
        days = leave_service.preview(user["id"], leave_type, start, end)
    except LeaveRuleError as error:
        return {"ok": False, "message": str(error)}
    return {"ok": True, "message": f"This request will use {days_text(days)} of {leave_type} leave."}


@router.post("/leave/{request_id}/cancel")
def cancel_leave(request: Request, request_id: int, user: sqlite3.Row = Depends(current_user),
                 back: Annotated[str, Form()] = "/leave") -> RedirectResponse:
    """Cancel a request and return to the page the button was on."""
    try:
        leave_service.cancel(request_id, user)
        flash(request, "Leave request cancelled. Its days are available again.")
    except LeaveRuleError as error:
        flash(request, str(error), "error")
    return RedirectResponse(back if back in BACK_PAGES else "/leave", status_code=303)
