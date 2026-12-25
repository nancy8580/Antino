"""Pure employee rules: no database and no web code.

Form cleaning, who can be someone's manager, reporting loops, role changes and
deactivation. Every input is a plain value so each rule can be tested alone.
"""

import re
from collections.abc import Mapping
from datetime import date

from app.exceptions import RuleError
from app.validation import clean_text_field

ROLES = ("hr_admin", "manager", "employee")
MANAGER_ROLES = ("manager", "hr_admin")  # roles that can have a team

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_PATTERN = re.compile(r"^[A-Z0-9-]{2,20}$")
PHONE_PATTERN = re.compile(r"^[0-9+()\- ]{6,20}$")
MIN_PASSWORD_LENGTH = 8


def clean_profile_form(form: Mapping[str, str]) -> dict[str, str | None]:
    """Check the three fields anyone may edit on their own record."""
    phone = clean_text_field(form.get("phone", ""), "Phone", required=False, max_length=20)
    if phone and not PHONE_PATTERN.match(phone):
        raise RuleError("Phone can contain digits, spaces, +, - and brackets (6 to 20 characters).")
    return {
        "phone": phone,
        "address": clean_text_field(form.get("address", ""), "Address", required=False, max_length=300),
        "emergency_contact": clean_text_field(form.get("emergency_contact", ""), "Emergency contact",
                                              required=False, max_length=200),
    }


def clean_manager_id(text: str) -> int | None:
    """Read the manager drop-down: blank means no manager."""
    if not text.strip():
        return None
    try:
        return int(text)
    except ValueError:
        raise RuleError("Choose a manager from the list.") from None


def clean_employee_form(form: Mapping[str, str]) -> dict[str, object]:
    """Check every field of the HR add/edit form and return clean values to store."""
    code = form.get("employee_code", "").strip().upper()
    if not CODE_PATTERN.match(code):
        raise RuleError("Employee ID must be 2 to 20 letters, numbers or dashes, e.g. NW041.")
    email = form.get("email", "").strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise RuleError(f"'{email}' is not a valid email address." if email else "Email is required.")
    try:
        join_date = date.fromisoformat(form.get("join_date", "").strip())
    except ValueError:
        raise RuleError("Enter a valid joining date.") from None
    role = form.get("role", "")
    if role not in ROLES:
        raise RuleError("Choose a role: HR Admin, Manager or Employee.")
    return {
        "employee_code": code,
        "name": clean_text_field(form.get("name", ""), "Name", required=True, max_length=100),
        "email": email,
        "department": clean_text_field(form.get("department", ""), "Department", required=True, max_length=60),
        "designation": clean_text_field(form.get("designation", ""), "Designation", required=True,
                                        max_length=80),
        "join_date": join_date.isoformat(),
        "role": role,
        "manager_id": clean_manager_id(form.get("manager_id", "")),
        **clean_profile_form(form),
    }


def check_new_password(password: str, confirm: str) -> None:
    """Refuse a new password that is too short or was typed differently twice."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise RuleError(f"The new password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if password != confirm:
        raise RuleError("The two new passwords do not match.")


def creates_loop(employee_id: int, manager_id: int, manager_of: Mapping[int, int | None]) -> bool:
    """Tell whether making manager_id this employee's manager would create a reporting loop.

    Walks up from the proposed manager through their managers. Reaching the
    employee means the employee would end up managing themselves indirectly.
    The `seen` set stops the walk if old data already contains a loop.
    """
    seen: set[int] = set()
    current: int | None = manager_id
    while current is not None and current not in seen:
        if current == employee_id:
            return True
        seen.add(current)
        current = manager_of.get(current)
    return False


def check_manager_choice(employee_id: int | None, manager: Mapping[str, object] | None,
                         manager_id: int | None, manager_of: Mapping[int, int | None]) -> None:
    """Refuse a manager that does not exist, is inactive, cannot have a team, or makes a loop.

    employee_id is None for a new employee, who cannot be part of a loop yet.
    """
    if manager_id is None:
        return
    if manager_id == employee_id:
        raise RuleError("An employee cannot be their own manager.")
    if manager is None:
        raise RuleError("Choose a manager from the list.")
    if not manager["is_active"]:
        raise RuleError(f"{manager['name']} is deactivated and cannot be a manager.")
    if manager["role"] not in MANAGER_ROLES:
        raise RuleError(f"{manager['name']} is not a Manager or HR Admin, so cannot have a team.")
    if employee_id is not None and creates_loop(employee_id, manager_id, manager_of):
        raise RuleError(f"This would create a reporting loop: {manager['name']} already "
                                f"reports to this employee, directly or through others.")


def check_role_change(old_role: str, new_role: str, active_reports: int, active_hr_admins: int) -> None:
    """Refuse a role change that would leave a team without a manager or the company without HR."""
    if new_role == "employee" and active_reports > 0:
        raise RuleError(f"Reassign their {active_reports} direct report(s) before making them "
                                f"an Employee.")
    if old_role == "hr_admin" and new_role != "hr_admin" and active_hr_admins <= 1:
        raise RuleError("There must always be at least one active HR Admin.")


def check_deactivate(actor_id: int, target_id: int, active_reports: int) -> None:
    """Refuse deactivating yourself, or a manager who still has an active team.

    The last HR Admin is safe here too: only HR can deactivate, and nobody can
    deactivate themselves, so another active HR Admin always remains.
    """
    if actor_id == target_id:
        raise RuleError("You cannot deactivate your own account.")
    if active_reports > 0:
        raise RuleError(f"Reassign their {active_reports} direct report(s) before deactivating "
                                f"them.")
