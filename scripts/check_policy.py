"""Ask the REAL language model 10 questions about the sample policy and report each result.

7 questions are answered in the policy (each must come back with the right
section and a quote that passed the check); 3 are not in the policy (each must
come back as "I don't know"). This is the only code that uses the real network
on purpose; the automatic tests always use a fake model.

Run it from the project folder:  python scripts/check_policy.py
Exit code: 0 all passed, 1 something failed, 2 no API key set.
"""

import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))   # so "import app" works when run as a script

from app import config, llm, policy_assistant  # noqa: E402  (must come after the path line)
from app.documents import read_pages, split_sections  # noqa: E402

# Groq's free tier allows 8,000 tokens a minute (its x-ratelimit headers say so), and one
# question uses about 2,600 (the whole policy plus the model's reasoning and answer, measured
# on the first live run). So at most 3 questions a minute: one every 20 seconds.
FREE_TIER_TOKENS_PER_MINUTE = 8_000
TOKENS_PER_QUESTION = 2_600
PAUSE_SECONDS = 20

# (question, the section that answers it, or None when the policy does not cover it)
QUESTIONS = [
    ("How many days of casual leave do I get each year?", "2"),
    ("How long is the probation period for new employees?", "7"),
    ("What is the notice period after my probation is confirmed?", "8"),
    ("How many days a week can I work from home?", "5"),
    ("Within how many days must I submit an expense claim?", "6"),
    ("What are the core working hours?", "4"),
    ("What should I do if I lose my company laptop?", "10"),
    ("Does the company pay for health insurance for my family?", None),
    ("How many weeks of maternity leave can I take?", None),
    ("What is the yearly salary increase percentage?", None),
]


def check_one(question: str, expected_section: str | None, sections: list) -> tuple[bool, str]:
    """Ask one question; return whether the result is what we expected, and a line describing it."""
    try:
        result = policy_assistant.ask(question, sections)
    except llm.LLMError as error:
        return False, f"ERROR: {error}"
    if result is None:
        return expected_section is None, policy_assistant.NOT_COVERED
    described = f"{result.answer}\n      section {result.section.number} ({result.section.title}); quote: \"{result.quote}\""
    return result.section.number == expected_section, described


def main() -> int:
    """Run all ten questions and print a report; never prints the API key."""
    settings = config.llm_settings()
    if settings is None:
        print("LLM_API_KEY is not set, so the live check cannot run.")
        print("Add a line LLM_API_KEY=your-key to the .env file in the project folder, then run")
        print("  python scripts/check_policy.py")
        return 2
    sections = split_sections(read_pages(config.seed_dir() / "policy.pdf"))
    print(f"Live check against {settings.model} at {settings.base_url}")
    print(f"Sample policy: {len(sections)} sections\n")
    passed = 0
    for number, (question, expected) in enumerate(QUESTIONS, start=1):
        ok, described = check_one(question, expected, sections)
        passed += ok
        wanted = f"section {expected}" if expected else "I don't know"
        print(f"{number:2}. [{'PASS' if ok else 'FAIL'}] {question}\n    expected: {wanted}\n    got:      {described}\n")
        if number < len(QUESTIONS):
            time.sleep(PAUSE_SECONDS)
    print(f"{passed} of {len(QUESTIONS)} passed.")
    return 0 if passed == len(QUESTIONS) else 1


if __name__ == "__main__":
    sys.exit(main())
