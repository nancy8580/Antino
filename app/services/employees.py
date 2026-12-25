"""Database queries about employees."""

import sqlite3

from app import db


def find_by_email(email: str) -> sqlite3.Row | None:
    """Look up an employee by email (any letter case), active or not, for login."""
    return db.fetch_one("SELECT * FROM employees WHERE email = ?", (email.strip().lower(),))


def find_by_id(employee_id: int) -> sqlite3.Row | None:
    """Look up an employee by id, active or not, to load the signed-in user."""
    return db.fetch_one("SELECT * FROM employees WHERE id = ?", (employee_id,))
