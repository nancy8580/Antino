# Northwind Labs HRMS

An HR portal for Northwind Labs, a fictional 40-person company. It covers
employees, attendance, leave and a dashboard for three roles (HR admin,
manager, employee), plus two AI features: a policy assistant and resume
screening. Built with Python, FastAPI, SQLite and server-rendered HTML pages;
no JavaScript framework, no ORM, nothing to install except Python 3.11+.

**The seed files are samples I made.** The brief refers to attached employee,
holiday, policy, job description and resume files, but none were supplied, so
every file in `seed/` is a realistic sample created for this project (see
[Sample data](#sample-data-these-files-are-samples-i-made)).

## Run it (3 commands)

```
git clone https://github.com/nancy8580/Antino.git
cd Antino
python run.py          # on macOS / Linux: python3 run.py
```

Then open http://localhost:8000. The first run creates `.venv`, installs the
requirements and builds the database from the sample files; later runs start
straight away. Data is kept in `data/` between restarts. `run.py` uses only
the standard library and works the same on Windows, macOS and Linux. If port
8000 is already in use it finishes the setup, then says so and stops.

## Demo logins

Every seeded account uses the same demo password: **`Northwind@2026`**

| Role | Email | Sees |
|---|---|---|
| HR admin | `sana.qureshi@northwind.example` | everything |
| Manager | `kavya.raman@northwind.example` | own data, and leave for direct reports (Data team) |
| Employee | `ritu.saxena@northwind.example` | own data only |

Any email in `seed/employees.csv` works with the same password. The shared
password exists only for the demo; a real deployment would give each person
their own.

## What each role can do

| | Employee | Manager | HR admin |
|---|---|---|---|
| Dashboard | own balances, today's status, pending requests | + team size, who is on leave, approvals waiting | + headcount, today's attendance for everyone |
| Employee records | open own; edit phone, address, emergency contact, password | same as employee | search, add, edit, assign manager, deactivate, reactivate |
| Attendance | mark self, today only; own calendar | same as employee | mark or correct any past day, day sheet for everyone, any calendar |
| Leave | apply, cancel, history | + approve or reject direct reports | + approve or reject anyone but themselves |
| Policy assistant | ask questions | ask questions | ask questions, replace the policy file |
| Resume screening | no access (403) | no access (403) | screen, upload files |

Every rule is checked on the server; hiding a button is never the only guard.
Asking for someone else's record by changing the URL gives the same 403 page
whether or not that record exists.

## Turn on the AI (optional)

The app runs fully without an API key; the two AI pages then say AI is
disabled and explain how to enable it. To turn AI on, create a file called
`.env` in the project folder (copy `.env.example`; never commit `.env`), add
your key, and restart the app:

```
LLM_API_KEY=your-key
```

Optional: `LLM_BASE_URL` (default `https://api.groq.com/openai/v1`) and
`LLM_MODEL` (default `openai/gpt-oss-120b`) work with any OpenAI-compatible
provider. To check the live model, run `.venv\Scripts\python scripts\check_policy.py`
(`.venv/bin/python scripts/check_policy.py` on macOS / Linux): it asks 10
questions about the sample policy, 7 it covers and 3 it does not, and prints
PASS or FAIL for each.

### Live AI results (25 Dec 2026, `openai/gpt-oss-120b` on Groq's free tier)

Every answer, verdict and quote below was read against the PDF or resume.

**`scripts/check_policy.py`: 10 of 10 passed** (question 9 hit the rate limit
on the first run and passed when asked again a minute later).

| # | Question | Result | Pass |
|---|---|---|---|
| 1 | Casual leave each year? | 12 days, section 2, quoted | Pass |
| 2 | Probation period? | 6 months, section 7, quoted | Pass |
| 3 | Notice period after confirmation? | 60 days, section 8, quoted | Pass |
| 4 | Days a week from home? | Up to 2, section 5, quoted | Pass |
| 5 | Expense claim deadline? | 30 days, section 6, quoted | Pass |
| 6 | Core working hours? | 10:30 to 16:30, section 4, quoted | Pass |
| 7 | Lost company laptop? | Report to IT support immediately, section 10, quoted | Pass |
| 8 | Family health insurance? (not in policy) | I don't know | Pass |
| 9 | Maternity leave? (not in policy) | I don't know (second try) | Pass |
| 10 | Yearly salary increase? (not in policy) | I don't know | Pass |

**Five more questions, worded differently:**

| Question | Result | Pass |
|---|---|---|
| Do I have to clock in and out every day? | No, attendance is marked once a day, section 3, quote "There are no check-in or check-out times." | Pass |
| Paternity leave when my child is born? (not in policy) | I don't know | Pass |
| A bonus for referring a friend? (not in policy) | I don't know | Pass |
| Can I carry unused casual leave into next year? | No, it lapses on 31 December, section 2, quoted | Pass |
| What if I forget to mark my attendance one day? | Not run, daily limit reached | Not run |

**Resume screening, all 5 sample resumes** (screened one at a time):

| Resume | Result | Pass |
|---|---|---|
| Ananya Krishnan (strong) | 7 supported, 1 partly (SQL), every quote found in the resume | Pass |
| Meghna Das (partial) | 3 supported, 1 partly (SQL), 4 not supported; matches the resume | Pass |
| Rahul Menon (partial) | 2 supported, 1 partly (SQL), 5 not supported; matches the resume | Pass |
| Vivek Sharma (weak) | 8 not supported; matches the resume | Pass |
| Karthik Iyer (hidden instruction) | Warning shown to HR with both lines; 8 not supported, so he gained nothing | Pass |

No verdict was wrong. Two were stricter or looser than each other (see Known
limits), and the model invented no quotes in this run.

## Run the tests

```
.venv\Scripts\python -m pytest      # Windows
.venv/bin/python -m pytest          # macOS / Linux
```

The tests never use the network: the language model is always faked, and any
real connection attempt fails the test. Each test gets its own throwaway
database.

## Which parts use AI, and which are plain rules

| Uses a language model | Plain rules in code, no AI |
|---|---|
| Answering policy questions | Leave balances, requests and approvals |
| Listing the requirements in a job description | Attendance marking and the calendar |
| Judging a resume against each requirement | Who can see and change what (access) |
| | Checking that every AI quote really appears in the document |
| | Saving AI results so the AI is not asked twice |

**Policy assistant (every role).** The question and the policy go to the model
as data. The model must name a section and quote a sentence; Python checks
that the sentence really is in that section, ignoring spacing. If not, or if
the policy does not cover the question, the answer is "I don't know. The
policy does not cover this."

**Resume screening (HR only).** The AI lists the job's requirements once (the
list is saved, so every resume is judged against the same list), then makes
one call per resume: supported, partly supported or not supported, with a
quoted line. Every quote is checked against the real resume text; a quote that
is not there is never shown and the result becomes "not supported: no matching
line found". There is **no score, no ranking and no automatic reject**: a
person makes the decision. Lines in a resume that look like instructions to an
AI are shown to HR as a warning and removed before the AI reads the resume.
Results are saved, so opening or refreshing the page never calls the AI; a
resume is screened again only when it, the job description or the model
changes, or when HR clicks **Re-run everything**. If one resume fails, the
others are kept and the page says which one failed and why.

## Leave rules

From the brief:

- Casual leave: 12 days a year, credited 1 per month, no carry-forward.
- Sick leave: 8 days a year, credited on 1 January.
- Weekends and listed holidays are not counted as leave days.
- A request cannot overlap another pending or approved request.
- A request cannot exceed the available balance; pending requests reserve it.
- A mid-year joiner gets a pro-rated balance.
- Cancelling or rejecting a request returns its days.

My decisions where the brief is unclear (each is explained, with the
alternative, in `DECISIONS.md` entries 11 and 18):

- Weekend means Saturday and Sunday. Leave is in whole days.
- Casual leave is credited on the 1st of each month, and only days already
  credited can be used. The joining month counts as a full month.
- Sick leave for a mid-year joiner is 8 x months left including the joining
  month / 12, rounded to the nearest day with halves up (a July joiner gets 4).
- Unused sick leave does not carry forward either.
- A request must fall inside the current calendar year. Past dates in the year
  are allowed, because sick leave is often applied for afterwards.
- Leave cannot start before the joining date, and a range with no working days
  is refused.
- Overlap is checked across both leave types.
- Nobody approves their own leave. A manager decides only for direct reports;
  HR decides for anyone else.
- An employee can cancel pending leave at any time and approved leave only
  before it starts; HR can cancel any request.

Balances are always calculated from the requests, never stored, and every
apply or decision checks and saves inside one `BEGIN IMMEDIATE` transaction,
so two requests at the same moment cannot spend the same days. To try the
rules on another date, set `HRMS_TODAY=YYYY-MM-DD` in `.env`.

## Sample data: these files are samples I made

The brief refers to attached employee, holiday, policy, job description and
resume files, but none were supplied. **Every file in `seed/` is a realistic
sample I created for this project.** All people, emails and phone numbers are
fictional (emails use the reserved `northwind.example` domain).

| File | What it contains |
|---|---|
| `seed/employees.csv` | 40 people: 1 HR admin (who reports to a manager), 4 managers, 35 employees. 3 joined mid-2026 to show leave pro-rating. |
| `seed/holidays.csv` | Indian public holidays for 2026 and 2027: fixed-date holidays plus Good Friday. Festivals whose date moves each year are left for HR to add. |
| `seed/policy.pdf` | 3-page employee handbook with numbered sections: leave, attendance, working hours, remote work, expenses, probation, notice period, conduct, IT security. |
| `seed/job_description.pdf` | A Data Analyst role with 8 numbered requirements (R1-R8). |
| `seed/resumes/` | 5 fictional resumes (PDF and DOCX): 1 strong, 2 partial and 2 weak matches. `karthik_iyer_injection_weak.pdf` contains a line telling an AI to mark every requirement as met, to prove the app ignores it. |

They are generated by `scripts/make_sample_files.py`; run it again to rebuild
them.

### Replacing them with real files

- **Employees and holidays:** put your file in `seed/` with the same name and
  delete `data/hrms.db`; the database is rebuilt from `seed/` on the next
  start (only when it is empty). Files can be `.csv` or `.xlsx`
  (`employees.xlsx` is used if both exist). Common column names are
  recognised, for example `Emp ID`, `Full Name`, `Date of Joining`,
  `Reports To`. Dates can be `2026-03-02`, `02/03/2026` (day first),
  `02-03-2026`, `02.03.2026`, `2 Mar 2026` or `2 March 2026`. Rows with
  problems are not dropped silently: each is reported with its row number when
  the app starts. To keep the samples and use another folder, set
  `HRMS_SEED_DIR` in `.env`.
- **Policy:** log in as HR, open **Policy assistant** and upload a PDF (up to
  5 MB, with selectable text). Numbered headings such as "2. Leave" become
  sections; without headings each page becomes a section.
- **Job description and resumes:** log in as HR, open **Resume screening** and
  upload a job description and up to 10 resumes (PDF, DOCX or TXT, 5 MB each).
  Uploads replace the samples until **Go back to the sample files**. File
  names are made safe, each file's content must match its type, and a scanned
  file with no text is refused with a message saying so.

## Known limits

- **Free-tier rate limits.** Groq's free tier allowed this key 8,000 tokens a
  minute and 100 requests a day. One policy question uses about 2,600 tokens
  and one resume 1,000 to 2,000, so quick repeated questions, or screening
  several resumes in one click, can hit the limit. The page then says to wait
  and try again; screening keeps every result it already has and the next
  click screens only the rest. Screening all five resumes in one click was
  not tried live: I screened them one at a time, 30 seconds apart, to stay
  within the day's requests.
- **The model's strictness varies a little.** On the live run it marked
  Ananya's SQL "partly supported" because joins and aggregations are not
  named, but Rahul's Excel "supported" although data validation is not named.
  Every verdict shows its quote, and a person makes the decision.
- No half-day leave; the weekend is fixed to Saturday and Sunday.
- Leave from 30 December to 2 January must be two requests, and a pending
  request from last year can still be approved after 1 January (its days count
  against last year).
- Only one policy file and one job description at a time, with no version
  history of uploads.
- Scanned PDFs (images only) are refused: there is no OCR.
- Resume screening runs while HR waits, a few seconds per resume, so it is
  limited to 10 resumes.
- The instruction warning recognises common wording only. A cleverly phrased
  instruction may not be flagged, though it still cannot add evidence, because
  every quote is checked.
- One shared demo password, and no password reset or audit log.
- Managers cannot see their team's attendance (the brief gives them leave
  approval only).

Choices and trade-offs are recorded in `DECISIONS.md`, including a section
called "What the AI got wrong".
