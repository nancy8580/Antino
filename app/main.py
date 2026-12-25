"""Builds the FastAPI application: middleware, static files and routes."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import config, db, seed
from app.routes import home

APP_DIR = Path(__file__).resolve().parent


def create_app() -> FastAPI:
    """Create and wire up the application.

    Exists as a function (not a module-level object) so each test gets a fresh
    app that reads the settings in force at that moment.
    """
    db.init_db()
    seed.print_report(seed.seed_if_empty())
    app = FastAPI(title="Northwind Labs HRMS")
    app.add_middleware(SessionMiddleware, secret_key=config.session_secret())
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    app.include_router(home.router)
    return app
