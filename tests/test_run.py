"""Tests for run.py, the one-command start. Nothing is installed or started: each step is faked."""

import pytest

import run


@pytest.fixture
def steps(monkeypatch) -> list[str]:
    """Replace every setup step with one that only records its name."""
    called: list[str] = []
    for name in ("check_python_version", "ensure_venv", "install_requirements"):
        monkeypatch.setattr(run, name, lambda name=name: called.append(name))
    monkeypatch.setattr(run, "start_app", lambda: called.append("start_app") or 0)
    return called


def test_busy_port_still_finishes_the_first_run_setup(steps, monkeypatch):
    monkeypatch.setattr(run, "port_is_free", lambda: False)
    with pytest.raises(SystemExit, match="Port 8000 is already in use"):
        run.main()
    assert steps == ["check_python_version", "ensure_venv", "install_requirements"]


def test_free_port_sets_up_then_starts(steps, monkeypatch):
    monkeypatch.setattr(run, "port_is_free", lambda: True)
    with pytest.raises(SystemExit) as stopped:
        run.main()
    assert stopped.value.code == 0
    assert steps == ["check_python_version", "ensure_venv", "install_requirements", "start_app"]
