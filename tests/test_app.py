"""Tests for the minimal app and its settings."""

from datetime import date

import pytest

from app import config


def test_health_reports_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_home_page_shows_welcome(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Welcome to Northwind Labs HRMS" in response.text


def test_home_page_uses_overridden_today(client, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2026-03-02")
    assert "Monday, 02 March 2026" in client.get("/").text


def test_today_is_real_date_without_override():
    assert config.today() == date.today()


def test_today_rejects_badly_formatted_override(monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "02/03/2026")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        config.today()


def test_session_secret_is_created_once_and_reused(tmp_path):
    first = config.session_secret()
    assert len(first) == 64
    assert (tmp_path / "session_secret.txt").exists()
    assert config.session_secret() == first
