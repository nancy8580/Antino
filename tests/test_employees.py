"""Tests for employee records: access, HR changes, own-profile edits, deactivation and refusals."""

from datetime import date

import pytest

from app import db, leave_service
from app.seed import DEMO_PASSWORD
from app.services import employees

SANA = "sana.qureshi@northwind.example"    # HR admin, reports to Meera
KAVYA = "kavya.raman@northwind.example"    # manager of the Data team
MEERA = "meera.iyer@northwind.example"     # manager of Operations (and Sana)
RITU = "ritu.saxena@northwind.example"     # employee, reports to Kavya
NIKHIL = "nikhil.agarwal@northwind.example"


def person(email: str):
    return db.fetch_one("SELECT * FROM employees WHERE email = ?", (email,))


def hr_form(employee, **changes) -> dict:
    """The HR edit form filled with an employee's current values, plus changes."""
    form = {column: "" if employee[column] is None else str(employee[column])
            for column in employees.HR_COLUMNS}
    return {**form, **changes}


NEW_PERSON = {
    "employee_code": "NW041", "name": "Asha Rao", "email": "asha.rao@northwind.example",
    "phone": "", "department": "Data", "designation": "Analyst", "join_date": "2026-12-01",
    "role": "employee", "manager_id": "", "address": "", "emergency_contact": "",
    "password": "welcome-123", "confirm_password": "welcome-123",
}


# --- who can open what ------------------------------------------------------------

def test_employee_can_open_their_own_record(log_in_as):
    page = log_in_as(RITU).get(f"/employees/{person(RITU)['id']}")
    assert page.status_code == 200
    assert "Update my details" in page.text


def test_employee_requesting_another_record_gets_403(log_in_as):
    response = log_in_as(RITU).get(f"/employees/{person(NIKHIL)['id']}")
    assert response.status_code == 403
    assert "You can only open your own employee record." in response.text


def test_403_is_the_same_whether_or_not_the_id_exists(log_in_as):
    client = log_in_as(RITU)
    existing = client.get(f"/employees/{person(NIKHIL)['id']}")
    missing = client.get("/employees/99999")
    assert existing.status_code == missing.status_code == 403
    assert existing.text == missing.text


def test_manager_cannot_open_a_reports_record(log_in_as):
    assert log_in_as(KAVYA).get(f"/employees/{person(RITU)['id']}").status_code == 403


@pytest.mark.parametrize("url", ["/employees", "/employees/new"])
def test_manager_opening_an_hr_page_gets_403(log_in_as, url):
    assert log_in_as(KAVYA).get(url).status_code == 403


def test_hr_gets_404_for_an_unknown_id(log_in_as):
    assert log_in_as(SANA).get("/employees/99999").status_code == 404


# --- search ------------------------------------------------------------------------

@pytest.mark.parametrize("query", ["ritu", "NW019", "ritu.saxena@", "data"])
def test_hr_search_by_name_id_email_or_department(log_in_as, query):
    page = log_in_as(SANA).get("/employees", params={"q": query}).text
    assert "Ritu Saxena" in page


def test_search_hides_deactivated_people_unless_asked(log_in_as):
    employees.deactivate(person(NIKHIL)["id"], person(SANA))
    client = log_in_as(SANA)
    assert "Nikhil Agarwal" not in client.get("/employees", params={"q": "nikhil"}).text
    assert "Nikhil Agarwal" in client.get("/employees", params={"q": "nikhil", "include_inactive": "true"}).text


# --- HR adds and edits -----------------------------------------------------------------

def test_hr_adds_an_employee_who_can_then_log_in(log_in_as, client):
    response = log_in_as(SANA).post("/employees/new", data=NEW_PERSON, follow_redirects=False)
    assert response.status_code == 303
    assert person("asha.rao@northwind.example")["employee_code"] == "NW041"
    client.post("/logout")
    login = client.post("/login", data={"email": "asha.rao@northwind.example", "password": "welcome-123"},
                        follow_redirects=False)
    assert login.status_code == 303


@pytest.mark.parametrize("field, value, message", [
    ("email", RITU, f"Email {RITU} is already used by Ritu Saxena."),
    ("employee_code", "nw019", "Employee ID NW019 is already used by Ritu Saxena."),
])
def test_duplicate_email_or_id_is_refused_and_form_kept(log_in_as, field, value, message):
    response = log_in_as(SANA).post("/employees/new", data={**NEW_PERSON, field: value})
    assert response.status_code == 400
    assert message in response.text
    assert 'value="Asha Rao"' in response.text


def test_hr_assigns_a_manager(log_in_as):
    ritu = person(RITU)
    log_in_as(SANA).post(f"/employees/{ritu['id']}/edit",
                         data=hr_form(ritu, manager_id=str(person(MEERA)["id"])))
    assert person(RITU)["manager_id"] == person(MEERA)["id"]


def test_managing_yourself_is_refused(log_in_as):
    kavya = person(KAVYA)
    response = log_in_as(SANA).post(f"/employees/{kavya['id']}/edit", data=hr_form(kavya, manager_id=str(kavya["id"])))
    assert response.status_code == 400
    assert "cannot be their own manager" in response.text


def test_reporting_loop_is_refused(log_in_as):
    meera = person(MEERA)  # Sana reports to Meera, so Meera cannot report to Sana
    response = log_in_as(SANA).post(f"/employees/{meera['id']}/edit",
                                    data=hr_form(meera, manager_id=str(person(SANA)["id"])))
    assert response.status_code == 400
    assert "reporting loop" in response.text
    assert person(MEERA)["manager_id"] is None


def test_manager_with_a_team_cannot_become_an_employee(log_in_as):
    kavya = person(KAVYA)
    response = log_in_as(SANA).post(f"/employees/{kavya['id']}/edit", data=hr_form(kavya, role="employee"))
    assert response.status_code == 400
    assert "Reassign their 8 direct report(s)" in response.text
    assert person(KAVYA)["role"] == "manager"


def test_last_hr_admin_cannot_be_removed(log_in_as):
    sana = person(SANA)
    response = log_in_as(SANA).post(f"/employees/{sana['id']}/edit", data=hr_form(sana, role="manager"))
    assert response.status_code == 400
    assert "at least one active HR Admin" in response.text


def test_employee_cannot_use_the_hr_edit_route(log_in_as):
    ritu = person(RITU)
    response = log_in_as(RITU).post(f"/employees/{ritu['id']}/edit", data=hr_form(ritu, role="hr_admin"))
    assert response.status_code == 403
    assert person(RITU)["role"] == "employee"


# --- own profile -----------------------------------------------------------------------

def test_extra_posted_fields_are_ignored(log_in_as):
    ritu = person(RITU)
    log_in_as(RITU).post(f"/employees/{ritu['id']}/profile", data={
        "phone": "+91 98765 43210", "address": "12 MG Road, Pune", "emergency_contact": "Mother, 98200 00000",
        "role": "hr_admin", "manager_id": str(ritu["id"]), "name": "Someone Else", "is_active": "0",
    })
    after = person(RITU)
    assert (after["phone"], after["address"]) == ("+91 98765 43210", "12 MG Road, Pune")
    assert (after["role"], after["manager_id"], after["name"], after["is_active"]) == \
        ("employee", ritu["manager_id"], "Ritu Saxena", 1)


def test_cannot_edit_someone_elses_profile(log_in_as):
    response = log_in_as(RITU).post(f"/employees/{person(NIKHIL)['id']}/profile", data={"phone": "123456"})
    assert response.status_code == 403


def test_bad_phone_is_refused_and_typed_values_kept(log_in_as):
    response = log_in_as(RITU).post(f"/employees/{person(RITU)['id']}/profile",
                                    data={"phone": "call me", "address": "Pune"})
    assert response.status_code == 400
    assert "Phone can contain digits" in response.text
    assert "Pune</textarea>" in response.text


def test_password_change_needs_the_current_password(log_in_as, client):
    ritu_id = person(RITU)["id"]
    log_in_as(RITU)
    wrong = client.post(f"/employees/{ritu_id}/password", data={
        "current_password": "nope", "new_password": "brand-new-1", "confirm_password": "brand-new-1"})
    assert "Your current password is not correct." in wrong.text
    client.post(f"/employees/{ritu_id}/password", data={
        "current_password": DEMO_PASSWORD, "new_password": "brand-new-1", "confirm_password": "brand-new-1"})
    client.post("/logout")
    login = client.post("/login", data={"email": RITU, "password": "brand-new-1"}, follow_redirects=False)
    assert login.status_code == 303


# --- deactivation ------------------------------------------------------------------------

def test_deactivation_keeps_history_blocks_login_and_cancels_pending_leave(log_in_as, client, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-03-10")
    ritu = person(RITU)
    leave_service.apply(ritu["id"], "casual", date(2026, 3, 2), date(2026, 3, 2), "past day")
    leave_service.approve(db.fetch_one("SELECT MAX(id) AS id FROM leave_requests")["id"], person(KAVYA))
    leave_service.apply(ritu["id"], "casual", date(2026, 3, 16), date(2026, 3, 16), "future day")

    page = log_in_as(SANA).post(f"/employees/{ritu['id']}/deactivate").text
    assert "Ritu Saxena was deactivated. Pending leave requests cancelled: 1." in page

    rows = {row["reason"]: row for row in leave_service.my_requests(ritu["id"])}
    assert rows["past day"]["status"] == "approved"  # history kept
    assert rows["future day"]["status"] == "cancelled"
    assert rows["future day"]["decision_note"] == employees.AUTO_CANCEL_NOTE
    assert person(RITU) is not None and person(RITU)["is_active"] == 0

    client.post("/logout")
    login = client.post("/login", data={"email": RITU, "password": DEMO_PASSWORD})
    assert "Email or password is incorrect." in login.text


def test_reactivation_restores_login(log_in_as, client):
    ritu_id = person(RITU)["id"]
    log_in_as(SANA).post(f"/employees/{ritu_id}/deactivate")
    client.post(f"/employees/{ritu_id}/reactivate")
    client.post("/logout")
    assert client.post("/login", data={"email": RITU, "password": DEMO_PASSWORD},
                       follow_redirects=False).status_code == 303


def test_cannot_deactivate_yourself(log_in_as):
    sana_id = person(SANA)["id"]
    page = log_in_as(SANA).post(f"/employees/{sana_id}/deactivate").text
    assert "You cannot deactivate your own account." in page
    assert person(SANA)["is_active"] == 1


def test_cannot_deactivate_a_manager_who_still_has_a_team(log_in_as):
    page = log_in_as(SANA).post(f"/employees/{person(KAVYA)['id']}/deactivate").text
    assert "Reassign their 8 direct report(s) before deactivating them." in page
    assert person(KAVYA)["is_active"] == 1


def test_manager_cannot_deactivate_anyone(log_in_as):
    assert log_in_as(KAVYA).post(f"/employees/{person(RITU)['id']}/deactivate").status_code == 403
    assert person(RITU)["is_active"] == 1
