# Decisions

Each entry records the decision, the options considered, how they differ, why
this one won, and its downside.

---

## 1. Web framework: FastAPI

**Options considered:** FastAPI, Django, Node.js (Express).

**How they differ:**
- **FastAPI** is a small Python framework. You add only what you need: routes,
  templates, sessions. Request data is checked by type hints.
- **Django** is "batteries included": its own ORM, admin site, auth, forms and
  migrations. Powerful, but a lot of framework to learn and explain.
- **Node.js** would mean JavaScript on the server and a second language and
  toolchain (npm) next to the Python AI work.

**Why FastAPI won:** the app is small (40 people, four modules), and every line
has to be explainable. FastAPI keeps the code short and visible, with no hidden
framework magic. It is Python, which is also the best language for the AI parts.
Its built-in TestClient makes route tests simple.

**Downside:** no built-in admin, auth or forms. Login, roles and form validation
have to be written by hand. That is more code, but it is code the author can
explain.

---

## 2. Database: SQLite

**Options considered:** SQLite, PostgreSQL.

**How they differ:**
- **SQLite** is a single file on disk, built into Python. No server to install.
- **PostgreSQL** is a separate database server. It is better at many users
  writing at the same time and has richer types, but needs installing,
  configuring and a password.

**Why SQLite won:** a reviewer must be able to run `python run.py` on Windows,
macOS or Linux with nothing else installed. 40 employees is a tiny amount of
data, and data still persists after a restart because it is a file in `data/`.

**Downside:** only one writer at a time and weaker type checking. For a real
company with heavy concurrent use you would move to PostgreSQL. Keeping plain SQL
in the services layer makes that move smaller.

---

## 3. Database access: built-in sqlite3 with plain SQL

**Options considered:** the built-in `sqlite3` module with parameterised SQL,
SQLAlchemy (ORM or Core).

**How they differ:**
- **sqlite3** sends SQL you write yourself. What you read is exactly what runs.
- **SQLAlchemy** maps tables to Python classes and writes the SQL for you. It
  handles relationships and switching databases, but adds a large library and
  its own concepts (sessions, models, lazy loading).

**Why sqlite3 won:** every query is visible and easy to explain line by line.
Parameterised queries (`?` placeholders) prevent SQL injection without an ORM.
Nothing to install.

**Downside:** more repetitive code (turning rows into dicts, writing each
query by hand) and no automatic migrations. Schema changes are handled with a
simple SQL schema file.

---

## 4. Pages: server-rendered Jinja2 instead of React

**Options considered:** server-rendered HTML with Jinja2, a React single-page app
talking to a JSON API.

**How they differ:**
- **Jinja2** builds the full HTML page on the server. The browser just shows it.
  Forms post back to the server.
- **React** runs in the browser, needs Node, npm and a build step, and needs a
  separate JSON API plus client-side state.

**Why Jinja2 won:** one language, no build step, no Node. Access checks happen
on the server for every page, because there is no client-side app that could be
tricked. Fewer moving parts to explain.

**Downside:** pages reload on every action, and very interactive screens are
harder. The small amount of plain JavaScript is kept for things like confirm
dialogs.

---

## 5. Session secret generated into data/ on first run

**Options considered:** a key set by hand in `.env`, a hard-coded key, a random
key generated on first run and saved in `data/session_secret.txt`.

**How they differ:** a hard-coded key would be in git, so anyone could forge a
login cookie. A key in `.env` is safe but is one more setup step a reviewer could
get wrong. A generated key needs no setup and never enters git (`data/` is
ignored).

**Why generated won:** safe by default with zero setup, and logins survive a
restart because the same key is reused.

**Downside:** deleting `data/` logs everyone out (and also deletes the database,
so that is expected). Several servers sharing a load balancer would each make
their own key; not an issue for one local server.

---

## 6. run.py reinstalls only when requirements.txt changes

**Options considered:** run `pip install` on every start, install only when
`.venv` is created, or compare `requirements.txt` with a copy saved after the
last successful install.

**How they differ:** installing every time is slow and fails offline. Installing
only on creation misses new packages added later. The saved copy catches any
change and skips the step otherwise.

**Why the saved copy won:** a second run is fast and works offline, and a new
requirement is still picked up.

**Downside:** if someone installs or removes packages in `.venv` by hand, run.py
will not notice. Deleting `.venv` and running again fixes it.

---

## 7. Data rules enforced in the schema with CHECK constraints

**Options considered:** validate only in Python, or also put CHECK, UNIQUE and
FOREIGN KEY constraints in the tables.

**How they differ:** Python validation gives friendly messages but any code
path that forgets it can store bad data. Database constraints cannot be
skipped, but their error messages are technical.

**Why both:** Python validation (seed loader, forms) gives clear messages to
people; the schema is the last line of defence against bugs. Examples: role
must be one of three values, dates must be real YYYY-MM-DD dates, a leave
cannot end before it starts, an employee cannot be their own manager, emails
and employee codes are unique (email ignoring case).

**Downside:** some rules are written twice (Python and SQL). Changing a
constraint later means rebuilding the table, because SQLite cannot alter a
CHECK in place. There is no migration tool, so a schema change during
development means deleting `data/hrms.db` and letting it be re-seeded.

---

## 8. Dates stored as ISO text (YYYY-MM-DD)

**Options considered:** ISO text, Unix timestamps (integers), SQLite's
Julian day numbers.

**How they differ:** ISO text is readable in any database viewer and sorts
correctly as plain text. Integers are compact but unreadable without
conversion.

**Why ISO text won:** readable, sorts correctly, works with SQLite's `date()`
functions and Python's `date.fromisoformat()`.

**Downside:** SQLite does not enforce the format by itself; the CHECK
constraints have to (see "What the AI got wrong").

---

## 9. Writes use BEGIN IMMEDIATE transactions

**Options considered:** Python sqlite3's default (a hidden BEGIN before the
first write), BEGIN DEFERRED, BEGIN IMMEDIATE.

**How they differ:** with a deferred transaction, two requests can both read
a leave balance of 2 days, and both then approve a 2-day leave: each sees the
old balance. BEGIN IMMEDIATE takes the write lock before the read, so the
second request waits (up to 5 seconds) and then sees the updated balance.

**Why IMMEDIATE won:** it closes that race with one line, and the
`transaction()` helper makes it the only way to write. Connections use
`isolation_level=None` so Python never starts a transaction behind our back.

**Downside:** only one write transaction at a time across the whole app. For
40 people this is unnoticeable; for thousands of concurrent writers it would
be a bottleneck (PostgreSQL row locks would be the next step).

---

## 10. Sample files are generated by a script, then committed

**Options considered:** hand-write the files in Word/Excel and commit them;
generate them with a script (`scripts/make_sample_files.py`) and commit both.
For PDFs: fpdf2 or reportlab.

**How they differ:** hand-made files cannot be reviewed in a diff and are hard
to change consistently (for example, if the leave rules change, the policy PDF
must change too). A script keeps all the content as readable text in one place.
fpdf2 is a small pure-Python library with a simple API; reportlab is more
powerful but larger and more complex.

**Why the script and fpdf2 won:** the content is reviewable in git, the files
can be rebuilt with one command, and the app still runs straight after a clone
because the generated files are committed too. fpdf2 is enough for headings,
paragraphs and bullets.

**Downside:** the PDFs are plain-looking, and fpdf2's built-in font only covers
Latin-1, so the text avoids symbols like the rupee sign ("INR 500" instead).
Rebuilding changes the binary files even when the text is the same, because
the generation time is stored inside them.

---

## 11. Leave pro-rating rule written into the sample policy

**Options considered:** for someone joining mid-year, give the full yearly
allowance; pro-rate by days; pro-rate by whole months, rounding up, to nearest
or down.

**How they differ:** a full allowance is unfair to longer-serving staff. Pro-
rating by days gives fractions, which do not fit "leave is taken in whole days".
Whole months is easy to explain; the rounding decides the edge cases.

**Why this rule won:** casual leave already accrues 1 day a month, so a joiner
simply earns from their joining month onward (the joining month counts). Sick
leave (8 days on 1 January) is pro-rated by months remaining, counting the
joining month, rounded down: July gives 8 x 6/12 = 4, September gives
8 x 4/12 = 2.67, so 2. Rounding down never grants more than the policy allows.

**Downside:** someone joining on the last day of a month still gets that month
counted. The leave rules in code must match this text exactly; if the rules
change, `scripts/make_sample_files.py` must be updated and rerun.

---

## 12. Seed only when the database is empty; skip and report bad rows

**Options considered:** (a) reload the seed files on every start; (b) load them
only when there are no employees; (c) for bad rows: stop the whole load, skip
silently, or skip and report each one.

**How they differ:** reloading every start would wipe changes made in the app
(a deactivated user would come back). Loading only into an empty database keeps
data across restarts. Stopping on the first bad row makes a 40-row file
unusable because of one typo; skipping silently hides the problem.

**Why (b) with skip-and-report won:** data persists across restarts, and HR
sees exactly which rows were skipped and why (`employees.csv row 4: '31/31/2026'
is not a date we recognise...; row skipped`), with row numbers that match what
Excel shows. A missing manager does not skip the employee; they are added
without a manager and the problem is reported. The emptiness check runs inside
the BEGIN IMMEDIATE transaction, so two copies of the app starting together
cannot both seed.

**Downside:** to reload changed seed files you must delete `data/hrms.db`.
Problems are printed in the terminal at startup, not shown in the web page.

---

## 13. Seed file formats: day-first dates, .xlsx preferred over .csv

**Options considered:** accept only one exact layout; recognise common column
names and several date formats.

**How they differ:** one exact layout is simpler code, but a real HR export
would almost never match it. Recognising aliases (`Emp ID`, `Date of Joining`,
`Reports To`) and formats (`2026-03-02`, `02/03/2026`, `2 Mar 2026`) means a
typical spreadsheet loads as-is.

**Why aliases won:** the brief asks for replaceable files. The alias lists are
plain data at the top of `app/seed.py`, easy to extend. Dates are read **day
first** because this is an Indian company: `03/04/2026` is 3 April. If both
`employees.xlsx` and `employees.csv` exist, the spreadsheet wins, on the
assumption that someone added it to replace the sample CSV.

**Downside:** a US-style file (month first) would be misread when the day is
12 or less, or rejected when it is over 12. ISO dates (`YYYY-MM-DD`) avoid
this and are recommended in the README.

---

## 14. Password hashing with scrypt from the standard library

**Options considered:** bcrypt (extra package), Argon2 (extra package,
`argon2-cffi`), PBKDF2 or scrypt from Python's `hashlib`.

**How they differ:** all four are deliberately slow password hashes. Argon2
is the current recommendation; bcrypt is long established; both need compiled
packages. PBKDF2 and scrypt are built into Python. scrypt is memory-hard
(needs 16 MB per guess here), which makes guessing on graphics cards
expensive; PBKDF2 is not.

**Why scrypt won:** strong, memory-hard, and no extra dependency. Each hash
has its own random salt and stores its settings (`scrypt$n$r$p$salt$hash`), so
the cost can be raised later without breaking old passwords. Checking uses
`hmac.compare_digest` so timing gives no hints.

**Downside:** every hash takes tens of milliseconds by design, so seeding 40
users takes about 2 seconds on first start. Tests avoid repeating this by
seeding once per run and copying the database file.

---

## What the AI got wrong

### httpx is deprecated for FastAPI's TestClient

- **What was wrong:** the AI listed `httpx` in `requirements.txt` for FastAPI's
  TestClient, from older knowledge. The current Starlette version (1.11) has
  deprecated that and asks for `httpx2`.
- **How it was caught:** the first test run passed but printed
  `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
- **The fix:** replaced `httpx` with `httpx2` in `requirements.txt` and raised the
  FastAPI minimum version to the one actually tested (0.168), so an old FastAPI
  that needs `httpx` cannot be picked. Tests then ran with no warnings. Done
  before the code was first committed.

### Date CHECK constraints let invalid dates through

- **What was wrong:** the AI's first schema used `CHECK (date(join_date) = join_date)`
  to make sure dates were real `YYYY-MM-DD` dates. It made two mistakes. First,
  for text that is not a date (`05/01/2026`) SQLite's `date()` returns NULL, so
  the comparison is NULL, and a CHECK that comes out NULL counts as passing.
  Second, SQLite 3.43 returns `2026-02-30` unchanged rather than rejecting it.
- **How it was caught:** the new schema tests
  `test_check_constraints_reject_bad_values` failed for exactly those two
  dates. Checking in a Python shell confirmed both behaviours.
- **The fix:** every date CHECK now reads `date(x, '+0 days') IS x`. The
  `'+0 days'` modifier makes SQLite normalise `2026-02-30` to `2026-03-02` (no
  longer equal), and `IS` returns false rather than NULL for non-dates. The
  tests then passed. Fixed before the schema was committed.
