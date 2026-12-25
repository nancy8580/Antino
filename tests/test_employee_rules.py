"""Tests for the pure employee rules."""

import pytest

from app.exceptions import RuleError
from app.employee_rules import (
    check_deactivate, check_manager_choice, check_new_password,
    check_role_change, clean_employee_form, clean_profile_form, creates_loop,
)

VALID_FORM = {
    "employee_code": " nw041 ", "name": " Asha Rao ", "email": "Asha.Rao@Northwind.example",
    "phone": "+91 90000 00041", "department": "Data", "designation": "Analyst",
    "join_date": "2026-12-01", "role": "employee", "manager_id": "2", "address": "", "emergency_contact": "",
}


def form_with(**changes) -> dict:
    return {**VALID_FORM, **changes}


# --- form cleaning ---------------------------------------------------------------

def test_valid_form_is_cleaned():
    fields = clean_employee_form(VALID_FORM)
    assert fields["employee_code"] == "NW041"
    assert fields["name"] == "Asha Rao"
    assert fields["email"] == "asha.rao@northwind.example"
    assert fields["manager_id"] == 2
    assert fields["address"] is None


@pytest.mark.parametrize("changes, message", [
    ({"employee_code": "N"}, "Employee ID must be 2 to 20"),
    ({"email": "not-an-email"}, "'not-an-email' is not a valid email address."),
    ({"email": ""}, "Email is required."),
    ({"name": "  "}, "Name is required."),
    ({"join_date": "31/12/2026"}, "Enter a valid joining date."),
    ({"role": "superuser"}, "Choose a role"),
    ({"manager_id": "abc"}, "Choose a manager from the list."),
    ({"phone": "call me"}, "Phone can contain digits"),
])
def test_bad_form_values_get_clear_messages(changes, message):
    with pytest.raises(RuleError, match=message):
        clean_employee_form(form_with(**changes))


def test_blank_manager_means_no_manager():
    assert clean_employee_form(form_with(manager_id=""))["manager_id"] is None


def test_profile_form_only_returns_the_three_profile_fields():
    cleaned = clean_profile_form({"phone": "98765 43210", "address": "Pune", "role": "hr_admin",
                                  "manager_id": "1", "name": "Hacker"})
    assert cleaned == {"phone": "98765 43210", "address": "Pune", "emergency_contact": None}


def test_new_password_rules():
    check_new_password("long-enough", "long-enough")
    with pytest.raises(RuleError, match="at least 8 characters"):
        check_new_password("short", "short")
    with pytest.raises(RuleError, match="do not match"):
        check_new_password("long-enough", "long-enougH")


# --- managers and loops -------------------------------------------------------------

# 1 manages 2, 2 manages 3, 3 manages 4. 5 has no manager.
MANAGER_OF = {1: None, 2: 1, 3: 2, 4: 3, 5: None}
ACTIVE_MANAGER = {"name": "Meera", "role": "manager", "is_active": 1}


def test_loop_found_through_a_chain():
    assert creates_loop(employee_id=1, manager_id=4, manager_of=MANAGER_OF)  # 4 -> 3 -> 2 -> 1


def test_direct_loop_found():
    assert creates_loop(employee_id=2, manager_id=3, manager_of=MANAGER_OF)


def test_no_loop_for_an_unrelated_manager():
    assert not creates_loop(employee_id=4, manager_id=5, manager_of=MANAGER_OF)


def test_existing_loop_in_old_data_does_not_hang():
    assert not creates_loop(employee_id=9, manager_id=1, manager_of={1: 2, 2: 1})


def test_manager_choice_refuses_a_loop():
    with pytest.raises(RuleError, match="reporting loop: Meera already reports to this employee"):
        check_manager_choice(1, ACTIVE_MANAGER, 4, MANAGER_OF)


def test_manager_choice_refuses_self():
    with pytest.raises(RuleError, match="cannot be their own manager"):
        check_manager_choice(3, ACTIVE_MANAGER, 3, MANAGER_OF)


def test_manager_must_be_active_and_able_to_have_a_team():
    with pytest.raises(RuleError, match="deactivated"):
        check_manager_choice(4, {**ACTIVE_MANAGER, "is_active": 0}, 5, MANAGER_OF)
    with pytest.raises(RuleError, match="not a Manager or HR Admin"):
        check_manager_choice(4, {**ACTIVE_MANAGER, "role": "employee"}, 5, MANAGER_OF)


def test_new_employee_can_get_any_active_manager():
    check_manager_choice(None, ACTIVE_MANAGER, 4, MANAGER_OF)


# --- role changes and deactivation -----------------------------------------------------

def test_manager_with_a_team_cannot_become_an_employee():
    with pytest.raises(RuleError, match="Reassign their 3 direct report"):
        check_role_change("manager", "employee", active_reports=3, active_hr_admins=1)


def test_manager_without_a_team_can_become_an_employee():
    check_role_change("manager", "employee", active_reports=0, active_hr_admins=1)


def test_last_hr_admin_cannot_change_role():
    with pytest.raises(RuleError, match="at least one active HR Admin"):
        check_role_change("hr_admin", "manager", active_reports=0, active_hr_admins=1)
    check_role_change("hr_admin", "manager", active_reports=0, active_hr_admins=2)


def test_cannot_deactivate_yourself():
    with pytest.raises(RuleError, match="your own account"):
        check_deactivate(actor_id=5, target_id=5, active_reports=0)


def test_cannot_deactivate_a_manager_with_a_team():
    with pytest.raises(RuleError, match="Reassign their 2 direct report"):
        check_deactivate(actor_id=5, target_id=1, active_reports=2)
