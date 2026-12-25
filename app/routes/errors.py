"""Friendly HTML error pages instead of FastAPI's default JSON errors."""

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.leave_rules import NotAllowed
from app.templating import templates


def render_error(request: Request, status: int, message: str) -> HTMLResponse:
    """Show the error page with a status code and a plain-language message."""
    return templates.TemplateResponse(request, "error.html", {"status": status, "message": message},
                                      status_code=status)


def http_error_page(request: Request, error: StarletteHTTPException) -> HTMLResponse:
    """Handle 403 from role checks, 404 for unknown pages, and similar."""
    return render_error(request, error.status_code, str(error.detail))


def not_allowed_page(request: Request, error: NotAllowed) -> HTMLResponse:
    """Handle a user trying to act on a leave request they have no right to."""
    return render_error(request, 403, str(error))
