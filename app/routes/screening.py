"""The resume screening page and its file uploads, for HR admins only."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from app import llm, screening, uploads
from app.documents import DocumentError
from app.exceptions import RuleError
from app.flash import flash, pop_flash
from app.security import require_role
from app.services import screening_files, screening_results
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
        "uploaded_job": screening_files.uses_uploaded_job(),
        "uploaded_resumes": screening_files.uses_uploaded_resumes(),
        "max_resumes": screening_files.MAX_RESUMES,
        "max_upload_mb": uploads.MAX_UPLOAD_BYTES // 1024 // 1024,
    }
    return templates.TemplateResponse(request, "screening.html", context)


def back_to_page() -> RedirectResponse:
    """After any change, show the page again (a refresh then repeats nothing)."""
    return RedirectResponse("/screening", status_code=303)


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
    return back_to_page()


def read_upload(upload: UploadFile) -> bytes:
    """Read at most one byte over the size limit, so a huge file is refused without loading all of it."""
    return upload.file.read(uploads.MAX_UPLOAD_BYTES + 1)


@router.post("/screening/job")
def upload_job(request: Request, user: sqlite3.Row = Depends(hr_only),
               job_file: Annotated[UploadFile | None, File()] = None) -> RedirectResponse:
    """HR: replace the job description. Its requirements are listed again at the next screening."""
    if job_file is None or not job_file.filename:
        flash(request, "Choose a job description file to upload.", "error")
        return back_to_page()
    try:
        name = screening_files.save_job(job_file.filename, read_upload(job_file))
        flash(request, f"New job description in use: {name}. Click Screen resumes to screen against it.")
    except DocumentError as error:
        flash(request, str(error), "error")
    return back_to_page()


def upload_message(added: list[str], refused: list[str]) -> str:
    """Say which resumes were added and which were refused, and why."""
    parts = []
    if added:
        parts.append(f"Added: {', '.join(added)}.")
    if refused:
        parts.append(f"Not added: {'; '.join(refused)}")
    return " ".join(parts)


@router.post("/screening/resumes")
def upload_resumes(request: Request, user: sqlite3.Row = Depends(hr_only),
                   resume_files: Annotated[list[UploadFile] | None, File()] = None) -> RedirectResponse:
    """HR: add one or more resumes. Each file is checked on its own, so one bad file does not stop the rest."""
    chosen = [upload for upload in resume_files or [] if upload.filename]
    if not chosen:
        flash(request, "Choose at least one resume to upload.", "error")
        return back_to_page()
    added, refused = [], []
    for upload in chosen:
        try:
            added.append(screening_files.save_resume(upload.filename, read_upload(upload)))
        except DocumentError as error:
            refused.append(f"{upload.filename}: {error}")
    flash(request, upload_message(added, refused), "error" if refused else "success")
    return back_to_page()


@router.post("/screening/resumes/remove")
def remove_resume(request: Request, user: sqlite3.Row = Depends(hr_only),
                  name: Annotated[str, Form()] = "") -> RedirectResponse:
    """HR: remove one uploaded resume."""
    try:
        screening_files.remove_resume(name)
        flash(request, f"Removed {name}.")
    except DocumentError as error:
        flash(request, str(error), "error")
    return back_to_page()


@router.post("/screening/reset")
def reset_files(request: Request, user: sqlite3.Row = Depends(hr_only)) -> RedirectResponse:
    """HR: go back to the sample job description and resumes."""
    screening_files.reset_to_samples()
    flash(request, "The sample job description and resumes are in use again.")
    return back_to_page()
