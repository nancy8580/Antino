"""The home dashboard and the health check."""

import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app import attendance_rules, config
from app.security import current_user
from app.services import dashboard
from app.templating import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home_page(request: Request, user: sqlite3.Row = Depends(current_user)) -> HTMLResponse:
    """Show the dashboard: everyone's own card, plus a team card for managers and a company card for HR."""
    today = config.today()
    context = {
        "user": user,
        "today": today,
        "me": dashboard.personal(user, today),
        "team": dashboard.team(user, today) if user["role"] == "manager" else None,
        "company": dashboard.company(user, today) if user["role"] == "hr_admin" else None,
        "day_labels": attendance_rules.DAY_LABELS,
    }
    return templates.TemplateResponse(request, "home.html", context)


@router.get("/health")
def health() -> dict[str, str]:
    """Report that the app is running, for a quick manual or automated check."""
    return {"status": "ok"}
