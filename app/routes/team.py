"""Team leave: managers and HR approve or reject requests, pending first."""

import sqlite3
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import config, leave_rules, leave_service
from app.flash import flash, pop_flash
from app.leave_rules import LeaveRuleError
from app.security import require_role
from app.templating import templates

router = APIRouter()

# Only these roles can open the page. Which requests each person may decide is
# still checked per request by leave_rules.check_decide.
can_open_team_page = require_role("manager", "hr_admin")


def team_rows(user: sqlite3.Row) -> tuple[list[sqlite3.Row], list[tuple[sqlite3.Row, bool]]]:
    """Split the requests this user may decide into pending and already-decided ones.

    Decided rows are paired with whether this user may still cancel them
    (only HR can cancel someone else's leave).
    """
    today = config.today()
    rows = leave_service.team_requests(user)
    pending = [row for row in rows if row["status"] == "pending"]
    decided = [
        (row, leave_rules.can_cancel(user["id"], user["role"], row["employee_id"], row["status"],
                                     date.fromisoformat(row["start_date"]), today))
        for row in rows if row["status"] != "pending"
    ]
    return pending, decided


@router.get("/team/leave", response_class=HTMLResponse)
def team_leave(request: Request, user: sqlite3.Row = Depends(can_open_team_page)) -> HTMLResponse:
    """Show the requests this manager or HR admin may decide."""
    pending, decided = team_rows(user)
    context = {"user": user, "flash": pop_flash(request), "pending": pending, "decided": decided}
    return templates.TemplateResponse(request, "team_leave.html", context)


def decide(request: Request, request_id: int, user: sqlite3.Row, note: str,
           approve: bool) -> RedirectResponse:
    """Approve or reject, then go back to the team page with the outcome.

    NotAllowed (someone else's team, or their own leave) is not caught here: it
    becomes a 403 page, so posting straight to the URL gets nowhere.
    """
    try:
        if approve:
            leave_service.approve(request_id, user, note)
            flash(request, "Request approved.")
        else:
            leave_service.reject(request_id, user, note)
            flash(request, "Request rejected. Its days are available to the employee again.")
    except LeaveRuleError as error:
        flash(request, str(error), "error")
    return RedirectResponse("/team/leave", status_code=303)


@router.post("/team/leave/{request_id}/approve")
def approve_leave(request: Request, request_id: int, user: sqlite3.Row = Depends(can_open_team_page),
                  note: Annotated[str, Form()] = "") -> RedirectResponse:
    """Approve one pending request, with an optional note."""
    return decide(request, request_id, user, note, approve=True)


@router.post("/team/leave/{request_id}/reject")
def reject_leave(request: Request, request_id: int, user: sqlite3.Row = Depends(can_open_team_page),
                 note: Annotated[str, Form()] = "") -> RedirectResponse:
    """Reject one pending request, with an optional note."""
    return decide(request, request_id, user, note, approve=False)
