"""The policy assistant page: everyone can ask, HR can replace the policy file."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from app import llm, policy_assistant
from app.documents import DocumentError, Section
from app.exceptions import RuleError
from app.flash import flash, pop_flash
from app.security import current_user, require_role
from app.services import policy_files
from app.templating import templates

router = APIRouter()
hr_only = require_role("hr_admin")


def policy_sections() -> tuple[list[Section], str | None]:
    """Read the policy in use; a broken file gives a message instead of a crash."""
    try:
        return policy_files.current_sections(), None
    except DocumentError as error:
        return [], str(error)


def render_policy_page(request: Request, user: sqlite3.Row, question: str = "",
                       result: policy_assistant.PolicyAnswer | None = None,
                       not_covered: bool = False, error: str | None = None) -> HTMLResponse:
    """Show the page: AI status, the ask form, any answer, the policy in use and HR's upload form."""
    sections, file_problem = policy_sections()
    context = {
        "user": user,
        "flash": pop_flash(request),
        "ai_enabled": llm.is_enabled(),
        "disabled_message": llm.DISABLED_MESSAGE,
        "question": question,
        "max_question": policy_assistant.MAX_QUESTION_CHARS,
        "result": result,
        "not_covered_text": policy_assistant.NOT_COVERED if not_covered else None,
        "error": error,
        "sections": sections,
        "file_problem": file_problem,
        "uploaded": policy_files.is_uploaded(),
        "is_hr": user["role"] == "hr_admin",
        "max_upload_mb": policy_files.MAX_UPLOAD_BYTES // 1024 // 1024,
    }
    return templates.TemplateResponse(request, "policy.html", context, status_code=400 if error else 200)


@router.get("/policy", response_class=HTMLResponse)
def policy_page(request: Request, user: sqlite3.Row = Depends(current_user)) -> HTMLResponse:
    """Everyone: open the assistant (it also explains when AI is disabled)."""
    return render_policy_page(request, user)


@router.post("/policy/ask", response_class=HTMLResponse)
def ask_policy(request: Request, user: sqlite3.Row = Depends(current_user),
               question: Annotated[str, Form()] = "") -> HTMLResponse:
    """Everyone: ask one question. The page shows a checked answer, "I don't know", or a clear problem."""
    try:
        sections = policy_files.current_sections()
        result = policy_assistant.ask(question, sections)
    except (RuleError, llm.LLMError) as error:
        return render_policy_page(request, user, question, error=str(error))
    return render_policy_page(request, user, question, result=result, not_covered=result is None)


@router.post("/policy/upload")
def upload_policy(request: Request, user: sqlite3.Row = Depends(hr_only),
                  policy_file: Annotated[UploadFile | None, File()] = None) -> RedirectResponse:
    """HR: replace the policy with an uploaded PDF, after checking its type, size and content.

    At most one byte over the limit is read, so a huge file is refused without
    loading all of it into memory.
    """
    if policy_file is None or not policy_file.filename:
        flash(request, "Choose a PDF file to upload.", "error")
        return RedirectResponse("/policy", status_code=303)
    data = policy_file.file.read(policy_files.MAX_UPLOAD_BYTES + 1)
    try:
        sections = policy_files.save_upload(policy_file.filename, data)
        flash(request, f"New policy in use: {policy_file.filename}, {len(sections)} sections found.")
    except DocumentError as error:
        flash(request, str(error), "error")
    return RedirectResponse("/policy", status_code=303)


@router.post("/policy/reset")
def reset_policy(request: Request, user: sqlite3.Row = Depends(hr_only)) -> RedirectResponse:
    """HR: go back to the sample policy."""
    policy_files.reset_to_sample()
    flash(request, "The sample policy is in use again.")
    return RedirectResponse("/policy", status_code=303)
