"""Login and logout pages."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import security
from app.templating import templates

router = APIRouter()

# One message for a wrong email, a wrong password and a deactivated account,
# so the page never reveals which emails have accounts.
LOGIN_FAILED = "Email or password is incorrect."


def render_login(request: Request, email: str = "", error: str | None = None) -> HTMLResponse:
    """Show the login form, with the email kept and an error if there is one."""
    status = 400 if error else 200
    return templates.TemplateResponse(request, "login.html", {"email": email, "error": error},
                                      status_code=status)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    """Show the empty login form."""
    return render_login(request)


@router.post("/login")
def login(request: Request, email: Annotated[str, Form()] = "",
          password: Annotated[str, Form()] = "") -> Response:
    """Check the submitted email and password; start a session if they match."""
    if not email.strip() or not password:
        return render_login(request, email, "Enter your email and password.")
    user = security.authenticate(email, password)
    if user is None:
        return render_login(request, email, LOGIN_FAILED)
    security.log_in(request, user)
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    """End the session and go back to the login page."""
    security.log_out(request)
    return RedirectResponse("/login", status_code=303)
