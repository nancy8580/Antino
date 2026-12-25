# CLAUDE.md: standing rules for this project

Northwind Labs HRMS is a take-home assessment. The author has to explain every
line to an interview panel, so simple, readable code always beats clever code.

## Stack (do not change)

- Python 3.11+, FastAPI, Jinja2 server-rendered HTML pages
- SQLite through the built-in `sqlite3` module with plain parameterised SQL
- One CSS file, very little plain JavaScript, pytest for tests
- No React, no Node, no ORM, no CDN links
- It must run on Windows, macOS and Linux (use `pathlib`, never hard-coded separators)

## Rules

1. **Code style.** Small functions with one job, clear names, type hints, and a
   short docstring saying *why* the function exists. No dead code, no duplicated logic.
2. **Layers stay separate.**
   - `app/routes/`: handle web requests only (read the form, call a service, render a page).
   - `app/services/` and `app/leave_service.py`: all database work.
   - `app/leave_rules.py`, `app/employee_rules.py` (and later `*_rules.py`): pure rules
     with no database or web code.
   - `app/llm.py`: the only file that talks to a language model. Tests never use the
     real network; they fake the model.
3. **Commits.** Every commit is one working step with a clear message. Run the
   tests before each commit and push right after it. Never backdate, never squash,
   never make empty commits to raise the count.
4. **DECISIONS.md is committed.** For every real choice, record: the decision, the
   options considered, how they differ, why this one won, and its downside. Keep a
   section called "What the AI got wrong". Add an entry only when a real mistake
   happens: what was wrong, how it was caught, the fix. Never invent one.
5. **PROJECT_GUIDE.md is private and must NEVER be committed.** It is in
   `.gitignore` from the first commit. Update it at the end of every prompt. For
   every file: what it is for and how it connects to the others. For every
   function: its current code, what it does line by line in simple English, why it
   exists, who calls it, and what would break without it.
6. **Secrets.** Never print, log or commit an API key. `.env` and `data/` are ignored.
7. **End of every prompt, report:** what was built, test results, commits pushed,
   and what the user should click to check it themselves.

## Access rules (enforced on the server, never only in the page)

- HR admin: full access.
- Manager: sees and approves leave for direct reports only.
- Employee: sees and edits only their own data.

## Useful commands

- Start the app: `python run.py` (then open http://localhost:8000)
- Run the tests: `.venv/Scripts/python -m pytest` (Windows) or `.venv/bin/python -m pytest` (macOS/Linux)
- Pretend today is another date: set `HRMS_TODAY=YYYY-MM-DD` in `.env`
