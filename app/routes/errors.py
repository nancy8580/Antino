"""Friendly HTML error pages instead of FastAPI's default JSON errors."""

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.exceptions import NotAllowed
from app.templating import templates

logger = logging.getLogger(__name__)


def render_error(request: Request, status: int, message: str) -> HTMLResponse:
    """Show the error page with a status code and a plain-language message."""
    return templates.TemplateResponse(request, "error.html", {"status": status, "message": message},
                                      status_code=status)


def http_error_page(request: Request, error: StarletteHTTPException) -> HTMLResponse:
    """Handle 403 from role checks, 404 for unknown pages, and similar."""
    return render_error(request, error.status_code, str(error.detail))


def not_allowed_page(request: Request, error: NotAllowed) -> HTMLResponse:
    """Handle a user trying to open or change something that is not theirs."""
    return render_error(request, 403, str(error))


def bad_request_page(request: Request, error: RequestValidationError) -> HTMLResponse:
    """Handle an address or form value in the wrong format, e.g. /employees/abc.

    FastAPI would otherwise answer with raw JSON listing the fields.
    """
    return render_error(request, 400, "Part of that address or form was not in the expected format.")


def server_error_page(request: Request, error: Exception) -> HTMLResponse:
    """Handle any unexpected crash with a calm page; the details go to the server log only."""
    logger.exception("Unexpected error on %s %s", request.method, request.url.path)
    return render_error(request, 500, "Something went wrong on our side. Please try again; "
                                      "if it keeps happening, tell HR what you were doing.")
