"""The one shared Jinja2 template loader, so every route renders pages the same way."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.security import ROLE_LABELS

templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
# Available in every template, e.g. {{ role_labels[user.role] }} -> "HR Admin".
templates.env.globals["role_labels"] = ROLE_LABELS
