"""Tests for the shared page features: error pages, navigation and accessibility hooks."""

from fastapi.testclient import TestClient

from app.main import create_app

RITU = "ritu.saxena@northwind.example"


def test_badly_formed_address_gets_a_friendly_page_not_json(log_in_as):
    response = log_in_as(RITU).get("/employees/abc")
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("text/html")
    assert "That request did not look right" in response.text


def test_unexpected_crash_shows_a_calm_500_page_without_details(seeded_db, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr("app.routes.home.dashboard.personal", broken)
    client = TestClient(create_app(), raise_server_exceptions=False)
    client.post("/login", data={"email": RITU, "password": "Northwind@2026"})
    response = client.get("/")
    assert response.status_code == 500
    assert "Something went wrong" in response.text
    assert "secret internal detail" not in response.text


def test_current_page_is_marked_in_the_navigation(log_in_as):
    page = log_in_as(RITU).get("/leave").text
    assert '<a href="/leave" aria-current="page">My leave</a>' in page
    assert '<a href="/" aria-current="page">' not in page


def test_every_page_has_a_skip_link_and_a_phone_viewport(client):
    page = client.get("/login").text
    assert 'class="skip-link" href="#main"' in page
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in page


def test_stylesheet_has_visible_focus_and_a_phone_layout(client):
    css = client.get("/static/style.css").text
    assert ":focus-visible" in css
    assert "@media (max-width: 640px)" in css
