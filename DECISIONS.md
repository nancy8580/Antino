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

## 11. Leave pro-rating for mid-year joiners (changed in Prompt 3)

**Options considered:** for someone joining mid-year, give the full yearly
allowance; pro-rate by days; pro-rate by whole months, rounding down, or to
the nearest day with halves up.

**How they differ:** a full allowance is unfair to longer-serving staff. Pro-
rating by days gives fractions, which do not fit "leave is taken in whole days".
Whole months is easy to explain; the rounding decides the edge cases. Rounding
down never grants more than the yearly rate; rounding to nearest is fairer on
average.

**Decision:** casual leave already accrues 1 day a month, so a joiner earns
from their joining month onward, and **the joining month counts as a full
month**. Sick leave is `8 x months left including the joining month / 12`,
**rounded to the nearest whole day, halves up**: July gives 4, June gives
4.67, so 5, September gives 2.67, so 3. (In Prompt 2 the sample policy said
"rounded down"; the author chose nearest-halves-up in Prompt 3, so the policy
text, the code and this entry were all changed together.) Rounding uses whole-
number arithmetic (`divide_round_half_up`) because Python's `round()` rounds
halves to the nearest even number (`round(2.5) == 2`).

**Downside:** someone joining on the last day of a month still gets that month
counted, and rounding up can grant up to half a day more than the exact
pro-rated amount. The leave rules in code must match the policy text exactly;
if the rules change, `scripts/make_sample_files.py` must be updated and rerun.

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

## 15. Signed cookie sessions, with the user re-read from the database every request

**Options considered:** (a) a signed cookie holding only the user id
(Starlette's SessionMiddleware); (b) a sessions table in the database with a
random session id in the cookie; (c) JWT tokens holding the user's role.

**How they differ:** (c) puts the role in the token, so a role change or
deactivation does not apply until the token expires. (b) can revoke sessions
server-side, but needs a table, cleanup of old rows, and more code. (a) needs
no table; the cookie is signed so it cannot be edited, but it cannot be
revoked on its own.

**Why (a) won:** the cookie stores only `user_id`, and `current_user()` loads
that employee from the database on every protected request. If they are
deactivated (or their role changes), it takes effect on their very next click,
which gives (b)'s main benefit without the table. The cookie is HttpOnly
(page scripts cannot read it), SameSite=Lax (not sent with form posts from
other sites) and expires after 8 hours.

**Downside:** one extra small query per request. "Log out everywhere" is not
possible without rotating the session secret. The cookie is not marked
Secure, because the demo runs on plain http://localhost; behind HTTPS,
`https_only=True` should be set.

---

## 16. Cross-site form posts refused by checking Origin / Sec-Fetch-Site

**Options considered:** a hidden CSRF token in every form; checking the
browser's `Origin` and `Sec-Fetch-Site` headers on every non-GET request;
relying on SameSite=Lax alone.

**How they differ:** tokens work in every browser but every form and every
test must carry one, which is easy to forget. Modern browsers send `Origin`
and `Sec-Fetch-Site` on form posts and a page cannot fake them, so one
middleware protects every route automatically. SameSite=Lax alone already
blocks most attacks but has had browser exceptions.

**Why the header check won:** one small function (`reject_cross_site_posts`)
covers every form, now and in later prompts, on top of SameSite=Lax. Requests
with neither header (curl, the test client) are allowed, because they are not
a browser being tricked by another site.

**Downside:** a very old browser that sends neither header would rely on
SameSite alone. Acceptable for an internal tool on current browsers.

---

## 17. One message for wrong email, wrong password and deactivated account

**Options considered:** specific messages ("no such email", "wrong password",
"account deactivated"), or one generic message.

**How they differ:** specific messages are friendlier but let anyone find out
which emails have accounts. A generic message reveals nothing.

**Why generic won:** "Email or password is incorrect." for all three. An
unknown email is still checked against a decoy hash, so it takes as long as a
wrong password and timing gives nothing away either. A blank form gets its own
clear message ("Enter your email and password."), since that reveals nothing.

**Downside:** a deactivated person is not told why they cannot log in; they
have to ask HR. There is no rate limit on login attempts yet, so scrypt's cost
is the only brake on guessing.

---

## 18. Leave rules where the brief is unclear (author's decisions)

The brief fixes the core rules (12 casual credited monthly, 8 sick on
1 January, no carry-forward, weekends and holidays not counted, no overlaps,
pending reserves balance, pro-rating, cancel/reject return days). These are
the gaps it leaves, and how each was closed. All of them live in
`app/leave_rules.py` and are tested in `tests/test_leave_rules.py`.

### 18a. Weekend = Saturday and Sunday; leave in whole days
- **Alternatives:** a configurable weekend (some Indian companies work
  alternate Saturdays); half days.
- **How they differ:** configurable weekends and half days need extra settings,
  columns and UI; whole days and a fixed weekend need none.
- **Why chosen:** matches the policy's Monday-to-Friday week; keeps day counts
  whole numbers (`days INTEGER` in the schema).
- **Downside:** no half days; a 6-day-week team would need a code change.

### 18b. Casual credited on the 1st of each month; only credited days can be used
- **Alternatives:** let people book the whole year's 12 days in advance; credit
  at the end of each month.
- **How they differ:** booking in advance lets someone take leave they have not
  earned yet and then resign; end-of-month credit delays every month by 30 days.
- **Why chosen:** "credited 1 per month" read literally: on 1 March you have 3
  casual days to use, whether the leave is in March or November.
- **Downside:** someone in February cannot book a 5-day casual trip for
  December until more days have been credited.

### 18c. Sick leave does not carry forward either
- **Alternative:** carry unused sick leave forward (some companies do).
- **Why chosen:** the brief says "no carry-forward" next to casual leave and is
  silent on sick; treating both the same keeps one simple rule: every
  1 January starts from the year's credits only, because balances are worked
  out per calendar year.
- **Downside:** someone who saved sick days loses them on 31 December.

### 18d. Requests must fall inside the current calendar year; past dates allowed
- **Alternatives:** allow next year's dates; forbid past dates.
- **How they differ:** next-year requests would spend next year's balance,
  which has not been credited yet. Forbidding past dates breaks sick leave,
  which is usually applied for after the absence.
- **Why chosen:** each request belongs to exactly one leave year, so the
  balance for a year is simply the sum of that year's requests; past dates in
  the year are allowed.
- **Downside:** leave from 30 Dec to 2 Jan has to be two requests, and the
  January part can only be requested from 1 January.

### 18e. No leave before the joining date; zero-working-day ranges refused
- **Alternative:** accept them and count 0 days.
- **Why chosen:** a request for days before someone worked here, or for a
  weekend only, is always a mistake; a clear message is more useful than a
  0-day request waiting for approval.
- **Downside:** none found.

### 18f. Overlap is checked across both leave types
- **Alternative:** check overlap only within the same leave type.
- **Why chosen:** a person cannot be on casual and sick leave on the same day;
  allowing it would double-spend days.
- **Downside:** to switch a pending casual request to sick, the person must
  cancel it and apply again.

### 18g. Who decides: never yourself; a manager for direct reports; HR for anyone else
- **Alternatives:** HR only decides when someone has no manager; managers
  decide for their whole department.
- **How they differ:** HR-only-as-fallback means nobody can step in when a
  manager is away; department-wide rights give managers more than "direct
  reports only" in the brief.
- **Why chosen:** matches the brief's role definitions (HR full access,
  managers for direct reports) plus a hard rule that nobody approves their own
  leave, including HR. The HR admin's own leave is decided by her manager.
- **Downside:** the four managers have no manager, so only HR can decide their
  leave; if the HR admin is away, managers' requests wait.

### 18h. Cancel: owner any time while pending, approved only before it starts; HR any
- **Alternatives:** no cancelling once approved; owner can cancel any time.
- **How they differ:** cancelling approved leave after it has started would
  rewrite days already taken; never cancelling approved leave forces people to
  take leave they no longer need.
- **Why chosen:** owners can change their plans until the leave starts; HR can
  correct anything (for example, someone came back early).
- **Downside:** a cancellation does not record who cancelled; the request
  just becomes "cancelled".

---

## 19. Leave balances are calculated from the requests, never stored

**Options considered:** a stored running balance per person and leave type,
updated on every apply/approve/reject/cancel; or calculating the balance each
time from the requests table.

**How they differ:** a stored total is one quick read, but every code path
that changes a request must also update the total correctly, and one missed
update makes it wrong forever. Calculating sums the person's requests (a
handful of rows) each time.

**Why calculating won:** the requests are the single source of truth, so the
balance cannot drift. "Reject and cancel return the days" needs no code at
all: a rejected or cancelled request simply stops counting. The January reset
is the same: only this year's requests count. The check and the save happen
in one BEGIN IMMEDIATE transaction (decision 9); `test_two_simultaneous_
requests_cannot_overspend` proves it, and fails if the transaction is made
DEFERRED.

**Downside:** slightly more work per page view (trivial for 40 people). There
is no history of balance changes other than the requests themselves.

---

## 20. Permission checked before status; unknown request ids answered with 403

**Options considered:** check "is it still pending?" first, or "may this
person decide it?" first; answer an unknown id with 404 or 403.

**How they differ:** checking status first would tell a manager from another
team that a request exists and is already approved. A 404 for unknown ids and
403 for other teams' ids would let someone probe which ids exist.

**Why chosen:** `_decide` and `cancel` check the right to act first, and a
missing id gives the same 403 page as a forbidden one. Only people allowed to
act on a request learn its status.

**Downside:** a mistyped id shows "not allowed" rather than "not found".

---

## 21. Apply form preview: a few lines of JavaScript calling the server's own check

**Options considered:** (a) no preview, only an error after submitting; (b) a
"Check" button that posts the form and re-renders the page; (c) a small script
that calls `GET /leave/preview` whenever the dates or type change; (d) the
rules re-written in JavaScript.

**How they differ:** (a) does not meet the brief ("shows the day count or the
problem before sending"). (b) needs no JavaScript but costs a full page
reload per check. (d) would duplicate every rule in a second language, and
the two copies would drift apart.

**Why (c) won:** `leave.js` is about 25 lines; the preview runs the exact
same `leave_service.preview()` → `leave_rules.check_request()` path as a real
submission, just without saving. The server still checks everything again on
submit, so the page works without JavaScript too (you just see the result
after sending).

**Downside:** one small request per change of date or type.

---

## 22. Success messages carried across the redirect in the session ("flash")

**Options considered:** render the page directly after a successful post; a
query-string flag (`/leave?sent=1`); a one-time message in the session.

**How they differ:** rendering directly means a browser refresh re-submits the
form (a duplicate leave request). A query flag survives in the address bar and
cannot carry details like the number of days.

**Why the session flash won:** after success the app redirects (POST →
redirect → GET), so refreshing is safe, and `flash()` / `pop_flash()` carry
one message that is shown exactly once. Failed forms are *not* redirected:
the page is re-rendered with status 400 and everything the user typed.

**Downside:** the message rides in the signed cookie, so it is limited to
short text (cookies hold about 4 KB).

---

## 23. Team leave guarded twice: by role, then per request

**Options considered:** only hide the Approve buttons; check the role on the
route; check each request's owner in the service.

**How they differ:** hiding buttons protects nothing: anyone can post to
`/team/leave/5/approve` directly. A role check alone would let any manager
approve any team's leave. A per-request check alone would work, but an
employee would still see an empty team page instead of a clear refusal.

**Why both:** `require_role("manager", "hr_admin")` on the routes keeps
employees out entirely (403), and `leave_rules.check_decide()` runs inside the
approve/reject transaction for every request, so a manager posting another
team's request id gets a 403 page and the request stays pending. The list the
page shows (`team_requests`) uses the same rule, but it is never trusted for
permission. Tests post directly to the URLs to prove this.

**Downside:** the rule "who may decide" is expressed twice: once as SQL for
the list and once in `check_decide`. Tests check the list shows a manager only
their direct reports and HR everyone but themselves, but nothing compares the
two automatically, so a change to one must be copied to the other.

---

## 24. Adding columns to an existing database: a small "add missing columns" step

**Options considered:** tell everyone to delete `data/hrms.db` after a schema
change; a migration tool (Alembic needs SQLAlchemy, decision 3); a short list
of added columns that `init_db()` adds with `ALTER TABLE ... ADD COLUMN` when
an older database lacks them.

**How they differ:** deleting the database loses every leave request and
change made in the app. A migration tool is the professional answer for many
schema versions, but brings a library and concepts to explain. The list is ten
lines and handles the one kind of change needed so far (new optional columns).

**Why the list won:** `address` and `emergency_contact` were added to
employees without losing anyone's data; the same step runs harmlessly on every
start. New databases simply get the columns from `SCHEMA`.

**Downside:** it only handles *adding* nullable columns. Renaming, removing or
changing a column would need a real migration.

---

## 25. Employee records: same 403 for "not yours" and "does not exist"

**Options considered:** 404 for unknown ids and 403 for other people's; one
403 for both (for non-HR users).

**How they differ:** with two different answers, an employee could change the
number in `/employees/17` and learn which ids exist, and so roughly how many
people work here and who was removed.

**Why one answer:** a non-HR user gets exactly the same 403 page for any id
that is not their own; a test compares the two responses byte for byte. HR can
open anyone, so HR gets a real 404 for an unknown id.

**Downside:** a mistyped URL shows "not allowed" rather than "not found".

---

## 26. Own-profile edits use a separate route that reads only three fields

**Options considered:** one edit route that receives every field and drops the
ones the user may not change; a separate `/profile` route whose function only
declares `phone`, `address` and `emergency_contact`, and whose SQL only
updates those three columns.

**How they differ:** dropping fields from a full form is a deny-list: forget one
and it becomes editable. Declaring only the allowed fields is an allow-list:
anything else posted (role, manager_id, name, is_active) is never read.

**Why the allow-list:** it is safe by construction, and the UPDATE statement
names only three columns as a second guard. HR uses a different route,
`/edit`, protected by `require_role("hr_admin")`. A test posts role,
manager_id, name and is_active to `/profile` and checks none changed.

**Downside:** two routes and two forms for editing a record.

---

## 27. Employee rules beyond the brief's list

The brief lists the refusals (duplicate email/ID, managing yourself, loops,
deactivating yourself, removing the last HR admin, demoting a manager who has a
team). Three more were needed to keep the data consistent:

- **A manager must be an active Manager or HR Admin.**
  - Alternative: allow anyone to be a manager.
  - Why refused: an Employee-role "manager" could not open Team leave, so
    their reports' leave would silently fall to HR; a deactivated manager can
    never log in to decide anything.
  - Downside: to give someone a team, HR changes their role first.
- **A manager who still has active reports cannot be deactivated.**
  - Alternative: allow it and leave the reports with an inactive manager.
  - Why refused: the same reason as "cannot demote a manager with a team";
    HR reassigns the team first, so nobody is left without a manager by
    accident.
  - Downside: one extra step when a manager leaves.
- **The last HR Admin is protected through role changes only.**
  - Deactivation already cannot remove the last HR Admin: only HR can
    deactivate and nobody can deactivate themselves, so another active HR
    Admin always remains. Writing a second check there would be dead code.

Reporting loops are found by walking up from the proposed manager through
their managers (`creates_loop`); reaching the employee means a loop. A `seen`
set stops the walk if older data already contains a loop.

---

## 28. New employees get a starting password chosen by HR

**Options considered:** give new people the shared demo password; email an
invitation link; HR types a starting password on the add form.

**How they differ:** the demo password is public in the README, so new real
accounts would be guessable. Invitation links need an email service and
expiring tokens. A starting password needs neither.

**Why HR's password:** simplest safe option for this app. The employee can
change it from their own record (the current password is required).

**Downside:** HR knows the starting password until the employee changes it;
nothing forces a change on first login.

---

## 29. Attendance is one status per day, not check-in and check-out times

**Options considered:** the first schema's check-in/check-out times; one status
(present, half-day, absent) per person per day.

**How they differ:** times need a clock-in button pressed twice a day, rules
for forgotten check-outs, and a rule turning hours into "half-day". A status is
what the brief asks for and what HR actually reports.

**Why a status:** it matches the brief exactly, and `UNIQUE (employee_id,
work_date)` makes "one mark per person per day" a database rule. Marking again
the same day replaces the mark (an upsert), and `marked_by`/`marked_at` record
who changed it last.

**The old table:** it was never used by any page, so `init_db()` drops it when
it is empty and stops with an error if it somehow has rows, rather than lose
data.

**Downside:** no record of hours worked, and only the latest change to a day
is kept, not the full history of corrections.

---

## 30. Attendance rules where the brief is open

- **Present on a weekend or holiday is allowed; absent is not.**
  - Alternative: refuse every mark on those days.
  - Why: people sometimes work a weekend; "absent" on a day nobody works
    makes no sense, which is what the brief rules out.
  - Downside: no extra pay or comp-off logic for weekend work.
- **A day of approved leave cannot be marked, even by HR.** The message tells
  HR to cancel the leave first. Weekends and holidays inside a leave range can
  still be marked, because leave does not cost those days (decision 18a).
- **If leave is approved for a day that already has a mark, the calendar shows
  leave.** Alternative: refuse to approve leave on marked days. Why: sick leave
  is often applied for afterwards (decision 18e), and the mark may be wrong;
  the leave decision is the later, deliberate one.
- **Managers do not see their team's attendance.** The brief gives managers
  leave approval only; attendance stays "own data" like other records.
  Alternative: show managers their reports' calendars. Downside: a manager has
  to ask HR about a report's attendance.
- **Deactivated employees cannot be marked**, and the day sheet lists only
  active people who had joined by that day.

---

## 31. The day sheet saves each row on its own

**Options considered:** one transaction for the whole sheet (all or nothing);
one transaction per row, with refused rows listed.

**How they differ:** all-or-nothing means one wrong row (say, "absent" on a
Saturday) throws away 39 correct marks. Per row keeps the good ones and names
each refused person with the reason.

**Why per row:** HR fixes one row instead of redoing the sheet. Each row goes
through exactly the same `mark()` function as a single mark, so the rules are
not written twice. Rows left on "No change" are skipped.

**Downside:** a half-saved sheet is possible; the message lists what was not
saved.

---

## 32. One dashboard page made of role cards, with counts computed live

**Options considered:** three separate dashboard pages, one per role; one page
that shows cards by role; storing daily summary counts in a table.

**How they differ:** separate pages repeat the personal part (balances, today's
status) three times. Stored summaries are fast but go stale whenever a mark or
leave decision changes.

**Why one page, live counts:** everyone sees their own card ("Me"); managers
also get "My team" and HR gets "Company today". The counts come from the same
functions the other pages use: HR's attendance numbers are counted from the
day sheet's rows, the manager's "on leave today" from the same rows filtered
to their reports, and "to decide" from the Team leave list. So the dashboard
can never disagree with those pages. For 40 people this costs well under a
second.

**Rules worth knowing:**
- Headcount counts active employees only.
- Today's attendance counts people who had joined by today. On a weekend or
  holiday they are not "not marked"; the page says how many have a day off.
- "On leave today" means approved leave on a working day, the same rule as
  the calendar (decision 30).

**Downside:** the dashboard runs a few queries per person; for thousands of
employees it would need a single grouped query or stored summaries.

---

## 33. Design: hand-written CSS with named colours, no framework

**Options considered:** a CSS framework (Bootstrap, Pico) copied into
`static/`; the single hand-written stylesheet, reorganised around CSS custom
properties (`--brand`, `--good-bg`, ...).

**How they differ:** a framework gives a polished look quickly but adds
thousands of lines nobody on the team wrote or can explain, and CDN links are
not allowed. One stylesheet of about 450 lines can be read end to end.

**Why hand-written:** every rule can be explained, and naming each colour once
means a status looks the same everywhere: "Approved" leave and a "Present"
day share the same green. The pass also removed duplicated rules that had
built up across prompts.

**What the pass covers:**
- Status is never colour alone: every pill and calendar cell writes its word.
- `:focus-visible` gives every link, button and field a thick yellow outline
  for keyboard users; a "Skip to content" link appears on the first Tab.
- The current page is marked in the navigation with `aria-current="page"`.
- On a phone (under 640px) the navigation wraps below the brand, cards get
  less padding, and wide tables scroll sideways inside their card.
- Empty lists show a dashed box saying what will appear there, often with
  the next step ("Apply for leave").
- Error pages say what happened in plain words, for 400, 403, 404 and 500.

**Downside:** no design system or component library; a much larger app
would want one.

---

## 34. Friendly pages for malformed requests and crashes

**Options considered:** FastAPI's defaults (JSON for a malformed address such
as `/employees/abc`, a bare "Internal Server Error" for a crash); HTML handlers
for both.

**How they differ:** the defaults are fine for an API but confusing in a
browser, and the JSON lists internal field names.

**Why handlers:** `RequestValidationError` now shows a 400 page, and any
unexpected exception shows a calm 500 page. The crash details go to the server
log only, never to the page; a test checks the exception text does not appear.

**Downside:** a developer debugging in the browser sees less; they read the
server log instead.

---

## 35. The LLM client: one small file using httpx2, not a provider SDK

**Options considered:** the provider's own SDK (the `openai` or `groq`
package); LangChain; a short client of our own over plain HTTP. For the HTTP
library: `httpx`, as the prompt said, or `httpx2`.

**How they differ:** an SDK or LangChain adds a large dependency and hides the
request behind many layers. Our own client is about 150 lines: one POST to
`/chat/completions`, every part of it visible and testable. Any
OpenAI-compatible provider works by changing `LLM_BASE_URL` and `LLM_MODEL`.

**Why httpx2:** the project already installs `httpx2` for FastAPI's test client
(see "What the AI got wrong": Starlette deprecated `httpx` in favour of it).
It is httpx's successor from the same author with the same API (`Client`,
`post`, `MockTransport`, `TimeoutException`), so using it means one HTTP
library instead of two.

**What the client does:**
- `temperature: 0` and `response_format: json_object`: the same question gives
  the same answer, as JSON.
- A 30-second timeout, so a stuck provider cannot hang a page.
- On "429 Too Many Requests" it waits (the provider's `Retry-After`, capped at
  10 s, else 2 s then 4 s) and tries again, up to 3 attempts in all. Other
  errors are not retried: a bad key or a wrong model will not fix itself.
- Every failure becomes an `LLMError` with a plain message: bad key, rate
  limit, provider down, unreachable, timeout, unreadable answer. Messages are
  built from fixed text; the provider's own error text is included only after
  `redact()` removes the key, and the settings object hides the key from
  `repr()`. A test checks no message contains the key.
- `ask_json(..., transport=..., sleep=...)`: tests pass a fake transport and a
  fake sleep, so they never use the network or wait. A conftest guard also
  makes any real connection fail during tests.

**Downside:** no streaming and no automatic support for provider-specific
features; if the project grew, an SDK might save time.

---

## 36. Policy answers: send the policy and check the quote, not a vector database

**Options considered:**
1. **Retrieval with a vector database** (RAG): cut the policy into chunks, turn
   each chunk into an embedding (a list of numbers) with an embedding model,
   store them in a vector database (Chroma, FAISS, pgvector), and for each
   question send only the most similar chunks to the model.
2. **Send the policy itself, then check the answer in plain Python**: split the
   policy into its numbered sections, send them with the question, and make the
   model return the section number and a sentence copied from it. Python then
   checks that the section exists and the sentence is really in it.

**How they differ:**
- *Size:* a vector database exists for documents far bigger than one request.
  This policy is about 7,000 characters (roughly 2,000 tokens), so the whole
  thing fits in one request with room to spare.
- *Moving parts:* RAG adds an embedding model (another API call or a large
  local model), a database to build and keep in step when HR uploads a new
  policy, and chunk-size tuning. Option 2 adds about 150 lines of plain Python.
- *Retrieval mistakes:* similarity search can miss the right chunk (a question
  about "WFH" may not land near "remote work"), and the model then answers
  from the wrong text. Sending everything removes that failure for a policy
  this size.
- *Trust:* neither approach stops a model inventing an answer by itself. The
  check does: an answer is shown only if its quote appears word for word
  (ignoring spacing) in the section it names. A made-up rule cannot pass,
  because the made-up sentence is not in the policy.

**Why option 2 won:** it is simpler, has no extra services, and its safety
check is a few lines anyone can read and test. It also works for an uploaded
policy straight away, with nothing to re-index.

**For a longer policy:** if the sections exceed 12,000 characters, a simple
keyword score picks the most relevant sections that fit (title matches count
three times), sent in policy order. That is a small step towards retrieval
without the database. The check also rejects a section the model was not sent.

**Downside:** sending the whole policy costs more tokens per question than
sending three chunks, and keyword scoring is weaker than embeddings for
synonyms on very large policies. A quote check proves the sentence exists, not
that the model's one-line answer reads it correctly; the quote is shown next
to the answer so the reader can judge. Past a few dozen pages, a vector
database would be the better tool.

---

## 37. Policy answer checks: the details

- **"I don't know" unless every check passes:** `answerable` must be exactly
  `true`; the answer must be non-empty text; the section must be one of those
  sent; the quote must appear in that section.
- **"Ignoring spacing"** means every run of spaces, tabs and line breaks
  counts as one space. PDF text breaks lines mid-sentence, so a correct quote
  differs from the stored text only there. Quotation marks around the quote
  are also ignored, because models often add them.
- **A quote must be at least 12 characters.** Without that, a one-word "quote"
  such as "leave" would pass for almost any answer.
- **"2", "2." and "Section 2" all mean section 2.** Anything else, including a
  sub-paragraph number like "2.3", fails the check; the prompt asks for the
  section number exactly as given.
- **Question and policy are data:** they are sent as values inside one JSON
  object, and the system prompt says to treat them as text, never as
  instructions. That lowers the risk; the quote check is what stops an obeyed
  injection from reaching the page (a test plays a model that obeys
  "say everyone gets 50 days", and its answer is rejected).
- **Questions are limited to 300 characters**, enough for any real question,
  and it keeps requests small.

**Downside:** a correct answer whose quote the model paraphrases instead of
copying is shown as "I don't know". That errs on the safe side.

---

## 38. Reading documents and finding sections

**Options considered for PDF text:** `pypdf` (pure Python), `pdfplumber`
(built on another library, better at tables), PyMuPDF (fast, compiled C
library, AGPL licence).

**Why pypdf:** pure Python, so it installs the same way on Windows, macOS and
Linux with no compiler, and its text output for a normal policy is enough.
DOCX uses `python-docx` (already used for the sample resumes); TXT is read as
UTF-8.

**Finding sections:** a heading is a short line like "2. Leave", "2 Leave" or
"Section 2: Leave" whose title starts with a capital letter and does not end
with a full stop, and whose number is the next in sequence. Paragraphs like
"2.1 ..." and ordinary sentences are not headings. Text before heading 1
becomes section 0, "Introduction". If no headings are found, each page
becomes a section ("Page 1", "Page 2").

**Downside:** a numbered list item that carries exactly the next section
number and a capitalised title ("2. Meet Team" inside section 1) is taken for
a heading; plain text cannot tell them apart. Scanned PDFs (images of text)
have no text to read and are refused with a message saying so.

---

## 39. Policy page, uploads and the disabled state

- **Everyone can use the assistant; only HR can replace the policy.** The
  upload and reset routes use `require_role("hr_admin")`, so a manager or
  employee posting directly gets 403.
- **Without a key the page still opens**, says "AI disabled" with the exact
  line to add to `.env`, disables the question box, and still lets people read
  the policy's sections. Asking anyway (a direct post) gives the same message
  instead of an error page. `config.llm_settings()` is the one place that
  decides, and nothing else in the portal depends on it.
- **Upload checks:** the name must end in `.pdf`; the content must start with
  `%PDF-` (the signature every PDF has); at most 5 MB (the route reads at most
  one byte over the limit); and the file must contain readable text, tested by
  actually reading it. The browser's "content type" is not trusted because the
  sender sets it.
  - Alternatives: trusting the content type (easily faked); accepting DOCX and
    TXT too (the prompt asks for PDF, and one format keeps the form simple).
- **Where the upload goes:** `data/policy.pdf` (not in git), written under a
  temporary name and swapped in with `os.replace` only after it reads
  correctly. A bad upload never leaves the assistant without a policy. "Go
  back to the sample policy" deletes the upload.
- **The policy is read again for each question**, not cached: a few pages take
  a fraction of a second, and an upload takes effect at once with nothing to
  clear.
- **Model output is escaped like any user text** by Jinja, so a reply
  containing HTML is shown as text (tested).

**Downside:** one policy for the whole company, with no version history of
uploads; and a scanned PDF (images only) is refused because there is no OCR.

---

## 40. Checking the live model with a script, not with the tests

**Options considered:** let some automatic tests call the real model; keep
every test fake and check the real model with a separate script.

**How they differ:** real calls in tests would be slow, cost money, fail
without a key or internet, and give different results as the model changes,
so the test suite would stop being trustworthy. A separate script can be run
on purpose, with the key, and its output read by a person.

**Why the script:** `pytest` stays fast and offline (a guard in `conftest.py`
makes any real connection fail). `scripts/check_policy.py` asks 10 fixed
questions: 7 the sample policy answers (each must come back with the right
section and a quote that passed the check) and 3 it does not (each must come
back as "I don't know"). It exits with 2 and instructions if no key is set,
and never prints the key.

**Downside:** the live behaviour is only checked when someone runs the script.

---

## 41. Resume screening: how the AI's judgement is checked

**What the AI does:** two jobs only. (1) Turn the job description into a list
of requirements. (2) For one resume, say for each requirement "supported",
"partly supported" or "not supported", with a line copied from the resume.
One call per resume, so one bad reply affects one candidate only.

**What plain Python does:**
- **Numbers the requirements itself** (R1, R2 ...) and keeps at most 15, each
  at most 300 characters. The list is saved and every resume is judged
  against the same list, so candidates are compared on equal terms.
- **Checks every quote** against the real resume text with the same check the
  policy assistant uses (moved into `app/quotes.py`, so there is one copy).
  A "supported" or "partly supported" verdict whose quote is not found
  becomes "not supported: no matching line found" and the invented quote is
  thrown away, never stored or shown. A missing or unreadable verdict becomes
  "not supported" with its own note.
- **The minimum quote length is 3 characters here** (12 for policy answers),
  because a skill word such as "SQL" in a resume is real evidence, while a
  policy answer needs a full sentence.

**Instructions hidden in a resume.** Options considered:
1. Send the whole resume and rely on the system prompt saying it is data.
2. Also find lines that look like instructions to an AI, warn HR about them,
   and remove them before the AI reads the resume.

Option 2 won. A short list of patterns ("ignore previous instructions",
"mark every requirement", "must be rated", "perfect match" ...) finds such
lines. They are shown to HR as a warning, the AI never sees them, and the
quote check runs on the same cleaned text, so no quote can come from them.
Even a model that obeys an instruction gains the candidate nothing, because
an obeying answer has no real quote behind it (tested both ways).

**No score and no automatic reject.** The output is evidence per requirement
for a person to read. A single number would hide which requirement is
missing and invite sorting people by it.

**Downside:** the patterns catch common wording only; a cleverly phrased
instruction may not be flagged. It still cannot invent evidence, because of
the quote check. And a real but weak line can still be quoted as
"supported"; HR sees the quote and judges it.

---

## 42. Saving screening results, and when the AI is called

**Options considered:**
1. Screen automatically when the page opens, if anything is missing.
2. The page only reads saved results; HR clicks **Screen resumes** to screen
   what is missing, or **Re-run everything**.

**How they differ:** option 1 makes opening a page slow (several AI calls)
and lets a browser's prefetch or a refresh spend AI calls. Option 2 keeps
`GET /screening` read-only and fast, and makes every AI call the result of a
deliberate click.

**Why option 2:** a page view should never cost anything or change data.
The "Screen resumes" click still screens only what is missing, so the rule
"re-run only when something changed or HR asks" holds.

**How "changed" is detected:** every saved row is keyed by the SHA-256
fingerprint of the job description file, the model name and (for results)
the resume file's fingerprint. Change any of them and the saved rows simply
no longer match, so there is nothing to invalidate by hand. A renamed file
with the same content keeps its result.

**Tables:** `screening_requirements` (the saved list), `screening_runs` (one
row per resume: done, or failed with the error) and `screening_results` (one
row per requirement). CHECK constraints say a failed run has an error and a
done one does not, and a quote is stored exactly when the verdict is
supported or partly supported. Results are deleted with their run
(`ON DELETE CASCADE`), so replacing a run never leaves stray results.

**One failure does not lose the rest:** each resume's outcome is saved in
its own short transaction as soon as it is known. A failed resume is saved as
"failed" with the reason, shown in its column, and is retried on the next
click. No transaction is held open while waiting for the AI, so the rest of
the portal is never locked out.

**Re-run everything** forgets the saved requirement list too, so it really
starts again. Otherwise a poor requirement list could only be replaced by
editing the job description.

**Downside:** screening runs inside the web request, so HR waits for it
(a few seconds per resume). For a handful of resumes that is fine; hundreds
would need a background job. Old results for an earlier job description are
kept, which costs a little disk space.

---

## 43. Uploads for screening, and one set of upload rules

**One module for every upload (`app/uploads.py`).** The policy upload had its
own checks; screening needed the same ones for three file types. Rather than
copy them, both now use `check_file` and `save_if_readable`. The policy
upload's messages became more specific as a result: a damaged PDF and a
scanned PDF now get different messages instead of one combined one.

**The checks:**
- **Type by name and by content.** The name must end in .pdf, .docx or .txt,
  and the first bytes must match: `%PDF-` for PDF, `PK` (a zip file) for DOCX,
  and no zero bytes for text. The browser's "content type" is not trusted,
  because the sender chooses it.
- **Size:** at most 5 MB; the route reads at most one byte more than that.
- **Readable text:** the file is saved to a holding folder and read back.
  A scanned image has no text and is refused with "contains no text that can
  be read (a scanned image needs OCR, which this app does not do)". Only a
  readable file is moved into place, with `os.replace`.
- **Safe names:** the folder part is dropped (both `/` and `\`), only
  letters, digits, `.`, `-` and `_` are kept, hidden names and Windows device
  names (`con`, `lpt1` ...) are changed, and long names are shortened. An
  upload can never be written outside its folder. Removing a resume looks the
  name up among the uploaded files, so a typed path such as `../hrms.db`
  matches nothing.

**Uploads replace the samples.** Options considered: add uploads next to the
five samples, or use uploads instead of them. Instead won, because assessors
testing their own resumes do not want five fictional people mixed in. "Go
back to the sample files" deletes the uploads. A job description upload
replaces the previous one, and the old file is removed only after the new one
is saved.

**At most 10 resumes,** because each is one AI call made while HR waits.

**Several resumes in one upload, each checked on its own:** one bad file is
reported by name and the good ones are still added.

**Downside:** two different names that become the same safe name (for
example `cv (1).pdf` and `cv_1_.pdf`) share one file, and the second replaces
the first. Uploading does not screen automatically; HR clicks "Screen
resumes", which then screens only the new files.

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

### Cookie-tampering test changed nothing

- **What was wrong:** the AI's first `test_tampered_cookie_is_rejected` edited
  the session cookie with `client.cookies.set(...)`. That did not replace the
  real cookie: it added a second cookie with the same name and no domain, and
  the server kept reading the untouched one. The test checked nothing.
- **How it was caught:** the test failed (the tampered client still got the
  home page). Printing the test client's cookie jar showed two `hrms_session`
  cookies.
- **The fix:** clear the jar before setting the tampered value, and assert
  that the tampered value is the one in the jar. The test then passed,
  showing that the signature check rejects an edited cookie.

### A test step that accepted any outcome

- **What was wrong:** in `test_failed_form_keeps_what_the_user_typed` the AI
  wrote a setup step (use 4 sick days first) followed by
  `assert status == 200 or status == 400`, which did not say what the step was
  meant to do. The step actually succeeds with a 303 redirect, so the assertion
  was wrong in both directions: it would have accepted a failed setup.
- **How it was caught:** the test failed on its first run with `303`.
- **The fix:** the setup step now asserts exactly `303` (the request was
  saved) before the real check, which expects `400` with the balance message
  and every typed value kept.

### A blanket find-and-replace restyled text that was not an empty state

- **What was wrong:** in the design pass the AI changed every
  `<p class="muted">` in six templates to the new dashed "empty state" box in
  one scripted replace. Three of those paragraphs were not empty states (the
  dashboard's subtitle, "days available" under a balance, and the Team leave
  introduction), so they would have been drawn as dashed boxes.
- **How it was caught:** reviewing the list of changed lines (`grep "empty"`)
  before running the tests.
- **The fix:** those three lines were set back to `muted` by line number; only
  real "nothing here yet" messages use `empty`. Fixed before the commit.

### Three test expectations written wrong

- **What was wrong:** while writing the Prompt 4 tests the AI guessed three
  expected values instead of working them out: a date as "Mon 02 Mar 2026"
  (the app writes "Mon 2 Mar 2026"); "Not marked: 1" for April when 7 April
  and today (8 April) are both unmarked, which makes 2 (the AI's own comment
  on that line said so); and an apostrophe typed into a template expected as
  `&#39;`, although Jinja escapes only inserted values, not template text.
- **How it was caught:** each test failed on its first run, and the failure
  message showed the real value.
- **The fix:** the code was right each time; the expected values were
  corrected. The lesson: work out expected numbers by hand from the sample
  data before writing the assertion.

### The first schema-upgrade test used a fake table

- **What was wrong:** to test adding `address` and `emergency_contact` to an
  older database, the AI first built a two-column `employees` table by hand.
  `init_db()` then failed creating an index on `manager_id`, a column the fake
  table lacked, so the test was checking a database that could never exist.
- **How it was caught:** the test failed with "no such column: manager_id".
- **The fix:** the test now builds the old database from the real `SCHEMA`
  with only the two new columns removed, then checks they are added and the
  existing row is kept.

### A docstring that promised more than the code did

- **What was wrong:** the AI's docstring for `find_heading` said numbered lists
  inside a section are "not taken for a new heading". The sequence rule only
  rejects list items whose number is not the next section number; a list
  "1. Collect Laptop, 2. Meet Team" inside section 1 still turned "2. Meet Team"
  into section 2.
- **How it was caught:** the AI's own test of that exact case failed, showing
  the sections "Joining", "Meet Team" instead of "Joining", "Leaving".
- **The fix:** the code was left as it is, because plain text cannot tell the
  two apart. The docstring now says what the rule really does and names the
  case it misses, the test checks a list the rule does handle, and decision 38
  records the limitation.

### Test helpers that broke before the app was even reached

- **What was wrong:** in the policy page tests, the AI's small PDF builder
  called `fpdf`'s `multi_cell` twice without moving back to the left margin,
  so the second call had no room and crashed. Separately, a check that an
  invented "30 days" answer was hidden searched the whole rest of the page,
  where the real policy text ("within 30 days of the expense") also appears.
- **How it was caught:** 6 of the new tests failed on their first run with
  "Not enough horizontal space" and a match inside section 6.
- **The fix:** the helper now passes `new_x=XPos.LMARGIN, new_y=YPos.NEXT`, as
  `scripts/make_sample_files.py` already did, and the check looks only inside
  the answer box. The app code did not change.

### A test line that could never fail

- **What was wrong:** in `tests/test_quotes.py` the AI wrote
  `assert not quote_found("", TEXT, min_chars=0) is False or True`. Because of
  `or True`, that line passes whatever the code does, so it tested nothing.
- **How it was caught:** reading the test file back before running it.
- **The fix:** the line was deleted; the next line already checks the real
  case (an empty quote is refused when a minimum length is set).

### Guessed which resume line the fake model would quote

- **What was wrong:** two screening page tests expected Ananya's experience
  line "Write advanced SQL daily ..." to be quoted for SQL. The fake model
  quotes the first line that mentions SQL, which is her summary line
  ("owning a question from SQL to dashboard ..."). The expectation was guessed
  instead of read from the resume text printed earlier.
- **How it was caught:** both tests failed on their first run.
- **The fix:** the tests now check her pandas line, which really is the first
  match. The app code did not change.

### run.py checked the port before setting anything up

- **What was wrong:** `run.py` (written in Prompt 1) checked whether port
  8000 was free before creating `.venv` and installing the requirements. On a
  machine where something else already used port 8000, the first run
  printed "Port 8000 is already in use" and installed nothing, although the
  README says the first run creates `.venv` and installs everything.
- **How it was caught:** the final assessor walk-through cloned the repo into
  an empty folder and ran `python run.py` while another copy of the app was
  using port 8000; afterwards there was no `.venv` in the clone.
- **The fix:** `main()` now sets up first and checks the port last, just
  before starting the server. `tests/test_run.py` records the order of the
  steps; its busy-port test fails on the old code and passes on the new.

### The sample policy kept describing check-in times after attendance changed

- **What was wrong:** the sample `policy.pdf` (Prompt 2) said employees check
  in and check out every day, and that a day with a check-in but no check-out
  is incomplete. In Prompt 4 attendance became one status per day (decision
  29), but the AI did not update the policy text. The policy assistant would
  have quoted rules the app does not have.
- **How it was caught:** while choosing questions for `scripts/check_policy.py`
  in Prompt 5, section 3 was read against the attendance code. It was listed
  as a known limit until it was fixed.
- **The fix:** section 3 now says attendance is marked once a day as Present,
  Half-day or Absent, with no check-in or check-out times; only the current
  day can be marked, and HR corrects past days. Section 5.2 no longer says
  "check in". `tests/test_documents.py` now checks that section 3 names the
  app's three statuses and that the old wording is gone. That test fails on
  the old PDF.

### The live check's 3-second pause was a guess, and too short

- **What was wrong:** `scripts/check_policy.py` (Prompt 5) waited 3 seconds
  between questions "to stay under free-tier rate limits". The AI chose that
  number without knowing the limit. Groq's free tier allows 8,000 tokens a
  minute, and one question uses about 2,600 tokens, so at most 3 questions fit
  in a minute.
- **How it was caught:** the first live run with a real key. Questions 1 to 8
  passed, then question 9 failed with "The AI provider's rate limit was
  reached". Asked again a minute later, it passed ("I don't know", as
  expected). The provider's `x-ratelimit` headers gave the real numbers.
- **The fix:** the script now names both numbers and waits 20 seconds between
  questions. `tests/test_check_policy.py` checks that the pause keeps ten
  questions under the token limit (it fails with the old 3 seconds), and that
  the script pauses between questions but not after the last one.
