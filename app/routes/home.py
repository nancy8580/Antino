"""The home page and the health check."""

import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app import config
from app.security import current_user
from app.templating import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home_page(request: Request, user: sqlite3.Row = Depends(current_user)) -> HTMLResponse:
    """Show the signed-in user's welcome page."""
    return templates.TemplateResponse(request, "home.html", {"user": user, "today": config.today()})


@router.get("/health")
def health() -> dict[str, str]:
    """Report that the app is running, for a quick manual or automated check."""
    return {"status": "ok"}
