# Note to the reviewers

Northwind Labs HRMS: employees, attendance, leave and a role-based dashboard
for HR, managers and employees, plus an AI policy assistant and AI resume
screening. FastAPI, SQLite (plain SQL), Jinja2 pages, pytest. Start it with
`python run.py`; details are in `README.md` and every choice is in
`DECISIONS.md`. No sample files were supplied, so the ones in `seed/` are
samples I made.

## Decisions where the brief was unclear

- **Leave** (my calls, `DECISIONS.md` 11 and 18): Saturday and Sunday weekend,
  whole days; casual credited on the 1st, only credited days usable; the
  joining month counts in full; sick for joiners = 8 x months left / 12,
  rounded half up; no carry-forward for sick either; requests inside the
  current year only (past dates allowed for sick leave); overlap checked
  across both types; nobody decides their own leave; approved leave can be
  cancelled only before it starts.
- **Attendance** is one status per day (present, half-day, absent), not
  check-in times; nobody can be absent on a weekend or holiday; approved leave
  cannot be overwritten (29, 30).
- **Access:** someone else's record and a record that does not exist both give
  the same 403, so IDs cannot be probed (25).
- **Policy assistant:** the whole policy is sent with each question and the
  model must quote it; Python checks the quote instead of using a vector
  database (36).
- **Resume screening:** evidence per requirement, with no score and no
  automatic reject; the page only reads saved results, and the AI runs when HR
  clicks (41, 42).

## AI tools used

- **Claude chat** helped me plan the build and draft the seven prompts,
  including the leave-rule choices above, which I reviewed and accepted.
- **Claude Code (Claude Opus 5.5)** wrote most of the code, tests, sample
  files and documents from those prompts, one step at a time; every commit is
  marked `Co-Authored-By: Claude Opus 5.5`. I ran and checked each step, and
  made few or no edits by hand.
- **At run time** the app calls an OpenAI-compatible model (Groq,
  `openai/gpt-oss-120b` by default). Live results with my key, read against
  the documents: the 10-question policy check passed 10 of 10 (one question
  needed a second try after the rate limit); 4 of 5 extra questions passed and
  the fifth was not run because the daily limit was reached; all 5 resumes
  were judged correctly, every quote was real, and the resume with a hidden
  instruction gained nothing. Details are in `README.md`.

## Two things the AI got wrong (from `DECISIONS.md`)

1. **Date checks let invalid dates through.** The first schema used
   `CHECK (date(x) = x)`. SQLite returns NULL for text that is not a date, a
   NULL check counts as passing, and `2026-02-30` came back unchanged. The new
   schema tests failed for exactly those dates. The fix is
   `date(x, '+0 days') IS x` on every date column.
2. **`run.py` checked the port before setting anything up**, so on a machine
   already using port 8000 the first run installed nothing. It was caught in
   the final walk-through, when I cloned the repo into an empty folder while
   another copy was running. The port is now checked last, and a test proves
   the order.

## With one more week

- Make the screening prompt equally strict for every requirement (today
  "partly" for one missing detail in one place, "supported" in another), and
  run the live checks again on a paid tier, without the free tier's limits.
- Move resume screening to a background job so HR does not wait, and allow
  more than 10 resumes.
- Add half-day leave, an audit log of who changed what, and per-person
  passwords with a reset flow.
- Decide what happens to requests still pending on 1 January (today they can
  still be approved and count against the old year).

Time spent: about X hours.
