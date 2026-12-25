"""The resume screening page, for HR admins only."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import llm, screening
from app.exceptions import RuleError
from app.flash import flash, pop_flash
from app.security import require_role
from app.services import screening_results
from app.templating import templates

router = APIRouter()
hr_only = require_role("hr_admin")


@router.get("/screening", response_class=HTMLResponse)
def screening_page(request: Request, user: sqlite3.Row = Depends(hr_only)) -> HTMLResponse:
    """HR: the requirements-by-resumes table, read from saved results only (never calls the AI)."""
    context = {
        "user": user,
        "flash": pop_flash(request),
        "ai_enabled": llm.is_enabled(),
        "disabled_message": llm.DISABLED_MESSAGE,
        "overview": screening_results.overview(),
        "labels": screening.VERDICT_LABELS,
    }
    return templates.TemplateResponse(request, "screening.html", context)


def finished_message(failed: list[str]) -> tuple[str, str]:
    """The message after a run: which resumes failed, or that everything is saved."""
    if failed:
        return (f"Could not screen: {', '.join(failed)}. The other resumes were saved. "
                "The reason is shown in each failed column; click Screen resumes to try those again."), "error"
    return "Screening finished. The results are saved, so refreshing this page does not ask the AI again.", "success"


@router.post("/screening/run")
def run_screening(request: Request, user: sqlite3.Row = Depends(hr_only),
                  rerun_all: Annotated[str, Form()] = "") -> RedirectResponse:
    """HR: screen the resumes that have no saved result, or all of them again on a re-run."""
    try:
        failed = screening_results.run(rerun_all=rerun_all == "yes")
    except (RuleError, llm.LLMError) as error:
        flash(request, str(error), "error")
    else:
        flash(request, *finished_message(failed))
    return RedirectResponse("/screening", status_code=303)
