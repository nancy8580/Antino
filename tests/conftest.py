"""Shared test fixtures."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, seed
from app.main import create_app


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch) -> None:
    """Give every test its own data folder, the real seed folder and the real date.

    Exists so tests never touch the real data/ folder and a value in a
    developer's .env cannot change test results.
    """
    monkeypatch.setenv("HRMS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HRMS_SEED_DIR", raising=False)
    monkeypatch.delenv("HRMS_TODAY", raising=False)


@pytest.fixture(scope="session")
def seeded_template(tmp_path_factory) -> Path:
    """Seed the sample data once per test run and return the database file.

    Hashing 40 passwords with scrypt takes about two seconds, so each test
    copies this file instead of seeding again.
    """
    folder = tmp_path_factory.mktemp("seeded")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HRMS_DATA_DIR", str(folder))
        patch.delenv("HRMS_SEED_DIR", raising=False)
        db.init_db()
        seed.seed_if_empty()
    return folder / "hrms.db"


@pytest.fixture
def seeded_db(seeded_template, tmp_path) -> None:
    """Give the test its own copy of the seeded sample database."""
    shutil.copy(seeded_template, tmp_path / "hrms.db")


@pytest.fixture
def client(seeded_db) -> TestClient:
    """Return a test browser talking to a fresh app with the sample data."""
    return TestClient(create_app())


@pytest.fixture
def log_in_as(client):
    """Return a function that signs the test client in as the given email."""
    def log_in(email: str) -> TestClient:
        response = client.post("/login", data={"email": email, "password": seed.DEMO_PASSWORD},
                               follow_redirects=False)
        assert response.status_code == 303, f"login failed for {email}"
        return client
    return log_in
