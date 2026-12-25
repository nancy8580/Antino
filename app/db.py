"""SQLite connection helpers and the database schema.

The database is one file, data/hrms.db. Every query uses ? placeholders, never
string formatting, so user input can never change the SQL.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from app import config

# Each table checks its own data, so a bug in Python code cannot store
# impossible values (an unknown role, a leave that ends before it starts).
# date(x, '+0 days') IS x is true only for a real calendar date written as
# YYYY-MM-DD: the '+0 days' makes SQLite turn 2026-02-30 into 2026-03-02, so
# it no longer matches, and IS (unlike =) is false, not NULL, for text that is
# not a date at all. A CHECK that comes out NULL would count as passing.
SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id             INTEGER PRIMARY KEY,
    employee_code  TEXT    NOT NULL UNIQUE,
    name           TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    email          TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (email LIKE '%_@_%._%'),
    phone          TEXT,
    department     TEXT    NOT NULL,
    designation    TEXT    NOT NULL,
    join_date      TEXT    NOT NULL CHECK (date(join_date, '+0 days') IS join_date),
    manager_id     INTEGER REFERENCES employees (id),
    role           TEXT    NOT NULL CHECK (role IN ('hr_admin', 'manager', 'employee')),
    password_hash  TEXT    NOT NULL,
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    address            TEXT,
    emergency_contact  TEXT,
    CHECK (manager_id IS NULL OR manager_id <> id)
);

CREATE TABLE IF NOT EXISTS holidays (
    id            INTEGER PRIMARY KEY,
    holiday_date  TEXT NOT NULL UNIQUE CHECK (date(holiday_date, '+0 days') IS holiday_date),
    name          TEXT NOT NULL CHECK (length(trim(name)) > 0)
);

CREATE TABLE IF NOT EXISTS attendance (
    id           INTEGER PRIMARY KEY,
    employee_id  INTEGER NOT NULL REFERENCES employees (id),
    work_date    TEXT    NOT NULL CHECK (date(work_date, '+0 days') IS work_date),
    status       TEXT    NOT NULL CHECK (status IN ('present', 'half_day', 'absent')),
    marked_by    INTEGER NOT NULL REFERENCES employees (id),
    marked_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (employee_id, work_date)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id             INTEGER PRIMARY KEY,
    employee_id    INTEGER NOT NULL REFERENCES employees (id),
    leave_type     TEXT    NOT NULL CHECK (leave_type IN ('casual', 'sick')),
    start_date     TEXT    NOT NULL CHECK (date(start_date, '+0 days') IS start_date),
    end_date       TEXT    NOT NULL CHECK (date(end_date, '+0 days') IS end_date),
    days           INTEGER NOT NULL CHECK (days > 0),
    reason         TEXT    NOT NULL CHECK (length(trim(reason)) > 0),
    status         TEXT    NOT NULL DEFAULT 'pending'
                           CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by     INTEGER REFERENCES employees (id),
    decided_at     TEXT,
    decision_note  TEXT,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (end_date >= start_date)
);

-- Resume screening, saved so that opening or refreshing the page never calls
-- the AI again. Every row is keyed by a fingerprint (SHA-256) of the job
-- description file and the model name, and results also by a fingerprint of
-- the resume file: change any of them and the saved rows no longer match, so
-- that resume is screened again.
CREATE TABLE IF NOT EXISTS screening_requirements (
    job_hash  TEXT    NOT NULL,
    model     TEXT    NOT NULL,
    position  INTEGER NOT NULL CHECK (position >= 1),
    text      TEXT    NOT NULL CHECK (length(trim(text)) > 0),
    PRIMARY KEY (job_hash, model, position)
);

CREATE TABLE IF NOT EXISTS screening_runs (
    job_hash     TEXT NOT NULL,
    model        TEXT NOT NULL,
    resume_hash  TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('done', 'failed')),
    error        TEXT,
    screened_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (job_hash, model, resume_hash),
    CHECK ((status = 'failed') = (error IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS screening_results (
    job_hash     TEXT    NOT NULL,
    model        TEXT    NOT NULL,
    resume_hash  TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    verdict      TEXT    NOT NULL CHECK (verdict IN ('supported', 'partly_supported', 'not_supported')),
    quote        TEXT,
    note         TEXT,
    PRIMARY KEY (job_hash, model, resume_hash, position),
    FOREIGN KEY (job_hash, model, resume_hash)
        REFERENCES screening_runs (job_hash, model, resume_hash) ON DELETE CASCADE,
    FOREIGN KEY (job_hash, model, position)
        REFERENCES screening_requirements (job_hash, model, position),
    CHECK ((verdict = 'not_supported') = (quote IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_employees_manager ON employees (manager_id);
CREATE INDEX IF NOT EXISTS idx_leave_employee ON leave_requests (employee_id, status);
"""


# Columns added after the first version of a table. CREATE TABLE IF NOT EXISTS
# never changes a table that already exists, so init_db adds these to older
# databases. Table and column names here are fixed text, never user input.
ADDED_COLUMNS = {
    "employees": {"address": "TEXT", "emergency_contact": "TEXT"},
}


def db_path() -> Path:
    """Return where the database file lives, so every caller uses the same file."""
    return config.data_dir() / "hrms.db"


def connect() -> sqlite3.Connection:
    """Open a connection with the settings every part of the app relies on.

    isolation_level=None turns off Python's hidden automatic transactions, so a
    transaction starts only where transaction() says BEGIN. Foreign keys are off
    by default in SQLite and must be switched on for each connection.
    """
    connection = sqlite3.connect(db_path(), isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Run a block of writes as one all-or-nothing unit.

    BEGIN IMMEDIATE takes the write lock at the start, not at the first write.
    So if two requests try to spend the same leave balance at the same moment,
    the second one waits until the first has committed and then reads the new
    balance, instead of both reading the old one.
    """
    with closing(connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")


def fetch_one(sql: str, params: tuple = ()) -> sqlite3.Row | None:
    """Run a read query and return the first row, or None if there is none."""
    with closing(connect()) as connection:
        return connection.execute(sql, params).fetchone()


def fetch_all(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    """Run a read query and return every row."""
    with closing(connect()) as connection:
        return connection.execute(sql, params).fetchall()


def add_missing_columns(connection: sqlite3.Connection) -> None:
    """Add any column from ADDED_COLUMNS that an older database does not have yet."""
    for table, columns in ADDED_COLUMNS.items():
        existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        for name, definition in columns.items():
            if name not in existing:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def drop_old_attendance_table(connection: sqlite3.Connection) -> None:
    """Remove the first version of the attendance table so SCHEMA can create the new one.

    The first schema stored check-in and check-out times; it was replaced by one
    status per day before any page used it, so the old table is always empty.
    If it somehow has rows, stop rather than lose them.
    """
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(attendance)")}
    if "check_in" not in columns:
        return
    if connection.execute("SELECT COUNT(*) FROM attendance").fetchone()[0]:
        raise RuntimeError("The old attendance table has rows; move them before upgrading.")
    connection.execute("DROP TABLE attendance")


def init_db() -> None:
    """Create missing tables and columns. Safe to run on every start: existing data is kept."""
    with closing(connect()) as connection:
        drop_old_attendance_table(connection)
        connection.executescript(SCHEMA)
        add_missing_columns(connection)
