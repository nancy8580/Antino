"""Shared test fixtures."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch) -> None:
    """Give every test its own data folder and the real date.

    Exists so tests never touch the real data/ folder and a value in a
    developer's .env cannot change test results.
    """
    monkeypatch.setenv("HRMS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HRMS_TODAY", raising=False)


@pytest.fixture
def client() -> TestClient:
    """Return a test browser talking to a fresh app."""
    return TestClient(create_app())
