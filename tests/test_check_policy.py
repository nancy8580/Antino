"""Tests for scripts/check_policy.py, using a fake model (the live run is done by hand)."""

import importlib.util
from pathlib import Path

import pytest

from app import llm
from app.documents import Section

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_policy.py"


def load_script():
    """Load the script as a module without running it."""
    spec = importlib.util.spec_from_file_location("check_policy", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def check_script(monkeypatch):
    """The script, with its pauses recorded instead of slept."""
    module = load_script()
    module.pauses = []
    monkeypatch.setattr(module.time, "sleep", module.pauses.append)
    return module


def test_questions_are_spaced_to_stay_under_the_free_tier_token_limit():
    """The first live run hit the rate limit with 3-second gaps; 20 seconds keeps 10 questions under it."""
    script = load_script()
    questions_per_minute = 60 / script.PAUSE_SECONDS
    assert questions_per_minute * script.TOKENS_PER_QUESTION <= script.FREE_TIER_TOKENS_PER_MINUTE


def test_it_pauses_between_questions_but_not_after_the_last(check_script, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "ask_json", lambda system_prompt, user_content: {"answerable": False})
    check_script.main()
    assert check_script.pauses == [check_script.PAUSE_SECONDS] * 9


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
