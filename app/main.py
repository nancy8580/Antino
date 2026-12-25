"""Builds the FastAPI application: middleware, static files and routes."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app import config, db, security, seed
from app.exceptions import NotAllowed
from app.routes import attendance, auth, employees, errors, home, leave, policy, screening, team

APP_DIR = Path(__file__).resolve().parent
SESSION_HOURS = 8


def create_app() -> FastAPI:
    """Create and wire up the application.

    Exists as a function (not a module-level object) so each test gets a fresh
    app that reads the settings in force at that moment.
    """
    db.init_db()
    seed.print_report(seed.seed_if_empty())
    app = FastAPI(title="Northwind Labs HRMS")
    # The session cookie is signed (tamper-proof), HttpOnly (page scripts cannot
    # read it) and SameSite=Lax (not sent with form posts from other sites).
    app.add_middleware(SessionMiddleware, secret_key=config.session_secret(),
                       session_cookie="hrms_session", max_age=SESSION_HOURS * 3600,
                       same_site="lax")
    app.add_middleware(BaseHTTPMiddleware, dispatch=security.reject_cross_site_posts)
    app.add_exception_handler(security.LoginRequired, security.redirect_to_login)
    app.add_exception_handler(StarletteHTTPException, errors.http_error_page)
    app.add_exception_handler(NotAllowed, errors.not_allowed_page)
    app.add_exception_handler(RequestValidationError, errors.bad_request_page)
    app.add_exception_handler(Exception, errors.server_error_page)
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    app.include_router(auth.router)
    app.include_router(home.router)
    app.include_router(leave.router)
    app.include_router(team.router)
    app.include_router(employees.router)
    app.include_router(attendance.router)
    app.include_router(policy.router)
    app.include_router(screening.router)
    return app
