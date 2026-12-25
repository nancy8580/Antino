"""Tests for scripts/check_policy.py, using a fake model (the live run is done by hand)."""

import importlib.util
from pathlib import Path

import pytest

from app import llm
from app.documents import Section

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_policy.py"


@pytest.fixture
def check_script():
    """Load the script as a module without running it."""
    spec = importlib.util.spec_from_file_location("check_policy", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAUSE_SECONDS = 0
    return module


def test_questions_are_seven_answerable_and_three_not(check_script):
    expected = [section for _, section in check_script.QUESTIONS]
    assert len(expected) == 10
    assert sum(section is not None for section in expected) == 7


def test_without_a_key_it_stops_and_says_what_to_do(check_script, capsys):
    assert check_script.main() == 2
    assert "Add a line LLM_API_KEY=your-key to the .env file" in capsys.readouterr().out


def test_a_model_that_never_answers_fails_the_seven_answerable_questions(check_script, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "ask_json", lambda system_prompt, user_content: {"answerable": False})
    assert check_script.main() == 1
    output = capsys.readouterr().out
    assert "3 of 10 passed." in output
    assert "test-key" not in output


def test_a_wrong_section_counts_as_a_failure(check_script, monkeypatch):
    sections = [Section("2", "Leave", "Each employee earns 12 days of casual leave per year.")]
    reply = {"answerable": True, "answer": "12 days.", "section": "2",
             "quote": "Each employee earns 12 days of casual leave per year"}
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "ask_json", lambda system_prompt, user_content: reply)
    ok, described = check_script.check_one("How long is probation?", "7", sections)
    assert not ok and "section 2 (Leave)" in described
