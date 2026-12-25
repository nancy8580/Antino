"""Employee pages: HR's list, add and edit forms; everyone's own record and password."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import employee_rules, leave_service
from app.exceptions import NotAllowed, RuleError
from app.flash import flash, pop_flash
from app.security import current_user, require_role
from app.services import employees
from app.templating import templates

router = APIRouter()
hr_only = require_role("hr_admin")

EMPTY_EMPLOYEE_FORM = {column: "" for column in employees.HR_COLUMNS} | {"role": "employee"}


def employee_form_fields(
    employee_code: Annotated[str, Form()] = "", name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "", phone: Annotated[str, Form()] = "",
    department: Annotated[str, Form()] = "", designation: Annotated[str, Form()] = "",
    join_date: Annotated[str, Form()] = "", role: Annotated[str, Form()] = "",
    manager_id: Annotated[str, Form()] = "", address: Annotated[str, Form()] = "",
    emergency_contact: Annotated[str, Form()] = "",
) -> dict[str, str]:
    """Collect the HR add/edit form's fields; shared by both routes as a dependency."""
    return {"employee_code": employee_code, "name": name, "email": email, "phone": phone,
            "department": department, "designation": designation, "join_date": join_date,
            "role": role, "manager_id": manager_id, "address": address,
            "emergency_contact": emergency_contact}


def visible_employee(user: sqlite3.Row, employee_id: int) -> sqlite3.Row:
    """Return the record if this user may open it, otherwise refuse.

    A non-HR user gets the same 403 for someone else's id as for an id that
    does not exist, so nobody can discover which ids exist by changing the URL.
    """
    if user["role"] != "hr_admin":
        if employee_id != user["id"]:
            raise NotAllowed("You can only open your own employee record.")
        return employees.find_by_id(employee_id)
    employee = employees.find_by_id(employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="There is no employee with that number.")
    return employee


def form_from_record(employee: sqlite3.Row) -> dict[str, str]:
    """Fill an edit form with the stored values (blank instead of None)."""
    return {column: "" if employee[column] is None else str(employee[column])
            for column in employees.HR_COLUMNS}


def render_record(request: Request, user: sqlite3.Row, employee: sqlite3.Row,
                  form: dict[str, str] | None = None, error: str | None = None,
                  error_section: str | None = None) -> HTMLResponse:
    """Show one employee record; after a failed form, keep what was typed and say which form failed."""
    context = {
        "user": user,
        "flash": pop_flash(request),
        "employee": employee,
        "is_hr": user["role"] == "hr_admin",
        "is_self": user["id"] == employee["id"],
        "form": form or form_from_record(employee),
        "managers": employees.manager_choices(),
        "reports": employees.direct_reports(employee["id"]),
        "leave_history": leave_service.my_requests(employee["id"]),
        "error": error,
        "error_section": error_section,
    }
    return templates.TemplateResponse(request, "employee_detail.html", context,
                                      status_code=400 if error else 200)


def render_new_form(request: Request, user: sqlite3.Row, form: dict[str, str],
                    error: str | None = None) -> HTMLResponse:
    """Show the add-employee form, keeping what was typed after an error."""
    context = {"user": user, "form": form, "managers": employees.manager_choices(), "error": error}
    return templates.TemplateResponse(request, "employee_new.html", context,
                                      status_code=400 if error else 200)


@router.get("/employees", response_class=HTMLResponse)
def employee_list(request: Request, user: sqlite3.Row = Depends(hr_only), q: str = "",
                  include_inactive: bool = False) -> HTMLResponse:
    """HR: search everyone by name, ID, email or department."""
    context = {"user": user, "flash": pop_flash(request), "q": q, "include_inactive": include_inactive,
               "results": employees.search(q, include_inactive)}
    return templates.TemplateResponse(request, "employee_list.html", context)


@router.get("/employees/new", response_class=HTMLResponse)
def new_employee_form(request: Request, user: sqlite3.Row = Depends(hr_only)) -> HTMLResponse:
    """HR: show an empty add-employee form."""
    return render_new_form(request, user, EMPTY_EMPLOYEE_FORM)


@router.post("/employees/new")
def create_employee(request: Request, user: sqlite3.Row = Depends(hr_only),
                    form: dict[str, str] = Depends(employee_form_fields),
                    password: Annotated[str, Form()] = "",
                    confirm_password: Annotated[str, Form()] = "") -> Response:
    """HR: add an employee; on a problem, show the form again with what was typed."""
    try:
        employee_id = employees.create(employee_rules.clean_employee_form(form), password, confirm_password)
    except RuleError as error:
        return render_new_form(request, user, form, str(error))
    flash(request, f"{form['name'].strip()} was added.")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)


@router.get("/employees/{employee_id}", response_class=HTMLResponse)
def employee_record(request: Request, employee_id: int,
                    user: sqlite3.Row = Depends(current_user)) -> HTMLResponse:
    """Show a record: HR may open anyone's, everyone else only their own."""
    return render_record(request, user, visible_employee(user, employee_id))


@router.post("/employees/{employee_id}/edit")
def edit_employee(request: Request, employee_id: int, user: sqlite3.Row = Depends(hr_only),
                  form: dict[str, str] = Depends(employee_form_fields)) -> Response:
    """HR: save changes to any field, including role and manager."""
    employee = visible_employee(user, employee_id)
    try:
        employees.update_by_hr(employee_id, employee_rules.clean_employee_form(form))
    except RuleError as error:
        return render_record(request, user, employee, form, str(error), "hr")
    flash(request, "Changes saved.")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)


@router.post("/employees/{employee_id}/profile")
def edit_own_profile(request: Request, employee_id: int, user: sqlite3.Row = Depends(current_user),
                     phone: Annotated[str, Form()] = "", address: Annotated[str, Form()] = "",
                     emergency_contact: Annotated[str, Form()] = "") -> Response:
    """Anyone: change phone, address and emergency contact on their own record.

    Only these three form fields are read. Extra fields someone adds to the
    post (role, manager_id, name...) are never even looked at.
    """
    if employee_id != user["id"]:
        raise NotAllowed("You can only edit your own record.")
    typed = {"phone": phone, "address": address, "emergency_contact": emergency_contact}
    try:
        employees.update_profile(employee_id, employee_rules.clean_profile_form(typed))
    except RuleError as error:
        return render_record(request, user, user, form_from_record(user) | typed, str(error), "profile")
    flash(request, "Your details were saved.")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)


@router.post("/employees/{employee_id}/password")
def change_own_password(request: Request, employee_id: int, user: sqlite3.Row = Depends(current_user),
                        current_password: Annotated[str, Form()] = "",
                        new_password: Annotated[str, Form()] = "",
                        confirm_password: Annotated[str, Form()] = "") -> Response:
    """Anyone: change their own password (the current one is required)."""
    if employee_id != user["id"]:
        raise NotAllowed("You can only change your own password.")
    try:
        employees.change_password(employee_id, current_password, new_password, confirm_password)
    except RuleError as error:
        return render_record(request, user, user, None, str(error), "password")
    flash(request, "Your password was changed.")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)


@router.post("/employees/{employee_id}/deactivate")
def deactivate_employee(request: Request, employee_id: int,
                        user: sqlite3.Row = Depends(hr_only)) -> RedirectResponse:
    """HR: deactivate someone; their login stops and pending leave is cancelled."""
    employee = visible_employee(user, employee_id)
    try:
        cancelled = employees.deactivate(employee_id, user)
        flash(request, f"{employee['name']} was deactivated. Pending leave requests cancelled: {cancelled}.")
    except RuleError as error:
        flash(request, str(error), "error")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)


@router.post("/employees/{employee_id}/reactivate")
def reactivate_employee(request: Request, employee_id: int,
                        user: sqlite3.Row = Depends(hr_only)) -> RedirectResponse:
    """HR: let a deactivated employee log in again."""
    employee = visible_employee(user, employee_id)
    try:
        employees.reactivate(employee_id)
        flash(request, f"{employee['name']} was reactivated.")
    except RuleError as error:
        flash(request, str(error), "error")
    return RedirectResponse(f"/employees/{employee_id}", status_code=303)
