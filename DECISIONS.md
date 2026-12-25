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
