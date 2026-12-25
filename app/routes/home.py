"""The home page and the health check."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import config
from app.templating import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home_page(request: Request) -> HTMLResponse:
    """Show the welcome page, so there is something to open in the browser."""
    return templates.TemplateResponse(request, "home.html", {"today": config.today()})


@router.get("/health")
def health() -> dict[str, str]:
    """Report that the app is running, for a quick manual or automated check."""
    return {"status": "ok"}
