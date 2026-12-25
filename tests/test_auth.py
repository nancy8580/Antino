"""Tests for login, sessions, role checks and cross-site form protection."""

import sqlite3

from fastapi import Depends
from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from app.security import require_role
from app.seed import DEMO_PASSWORD

HR_ADMIN = "sana.qureshi@northwind.example"
EMPLOYEE = "ritu.saxena@northwind.example"


def log_in(client: TestClient, email: str, password: str = DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


def deactivate(email: str) -> None:
    with db.transaction() as connection:
        connection.execute("UPDATE employees SET is_active = 0 WHERE email = ?", (email,))


def test_home_redirects_to_login_when_signed_out(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_login_works_and_shows_the_user(client):
    response = log_in(client, EMPLOYEE)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    page = client.get("/")
    assert "Welcome, Ritu Saxena" in page.text
    assert "Employee" in page.text


def test_login_ignores_email_letter_case(client):
    assert log_in(client, "Ritu.Saxena@NorthWind.example").status_code == 303


def test_wrong_password_fails(client):
    response = log_in(client, EMPLOYEE, "wrong-password")
    assert response.status_code == 400
    assert "Email or password is incorrect." in response.text
    assert client.get("/", follow_redirects=False).status_code == 303


def test_wrong_email_gives_the_same_message_as_wrong_password(client):
    wrong_email = log_in(client, "nobody@northwind.example")
    wrong_password = log_in(client, EMPLOYEE, "wrong-password")
    assert wrong_email.status_code == wrong_password.status_code == 400
    assert "Email or password is incorrect." in wrong_email.text


def test_blank_fields_get_a_clear_message(client):
    response = log_in(client, "", "")
    assert response.status_code == 400
    assert "Enter your email and password." in response.text


def test_deactivated_user_cannot_log_in(client):
    deactivate(EMPLOYEE)
    response = log_in(client, EMPLOYEE)
    assert response.status_code == 400
    assert "Email or password is incorrect." in response.text


def test_user_deactivated_mid_session_loses_access(client):
    log_in(client, EMPLOYEE)
    assert client.get("/").status_code == 200
    deactivate(EMPLOYEE)
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_logout_ends_the_session(client):
    log_in(client, EMPLOYEE)
    client.post("/logout")
    assert client.get("/", follow_redirects=False).status_code == 303


def test_session_cookie_is_httponly_and_samesite_lax(client):
    cookie = log_in(client, EMPLOYEE).headers["set-cookie"].lower()
    assert "hrms_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_tampered_cookie_is_rejected(client):
    log_in(client, EMPLOYEE)
    tampered = client.cookies.get("hrms_session")[:-4] + "AAAA"
    client.cookies.clear()  # set() alone would add a second cookie beside the real one
    client.cookies.set("hrms_session", tampered)
    assert client.cookies.get("hrms_session") == tampered
    assert client.get("/", follow_redirects=False).status_code == 303


def test_form_post_from_another_site_is_refused(client):
    response = client.post("/login", data={"email": EMPLOYEE, "password": DEMO_PASSWORD},
                           headers={"Origin": "https://evil.example"}, follow_redirects=False)
    assert response.status_code == 403


def test_cross_site_fetch_header_is_refused(client):
    response = client.post("/logout", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


def test_form_post_from_this_site_is_allowed(client):
    response = client.post("/login", data={"email": EMPLOYEE, "password": DEMO_PASSWORD},
                           headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert response.status_code == 303


def test_role_check_allows_listed_roles_only(seeded_db):
    app = create_app()

    @app.get("/hr-only")
    def hr_only(user: sqlite3.Row = Depends(require_role("hr_admin"))) -> dict:
        return {"name": user["name"]}

    client = TestClient(app)
    log_in(client, EMPLOYEE)
    assert client.get("/hr-only").status_code == 403
    log_in(client, HR_ADMIN)
    assert client.get("/hr-only").json() == {"name": "Sana Qureshi"}
