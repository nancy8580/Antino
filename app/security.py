"""Passwords, login sessions, role checks and protection against cross-site form posts."""

import hashlib
import hmac
import secrets
import sqlite3
from collections.abc import Callable
from functools import lru_cache
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response

from app.services import employees

# scrypt settings: n is the cost (memory and time), r the block size, p the
# parallelism. n=2**14, r=8 uses 16 MB and takes tens of milliseconds: cheap
# for one login, very expensive for someone trying millions of guesses.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16

ROLE_LABELS = {"hr_admin": "HR Admin", "manager": "Manager", "employee": "Employee"}

# Methods that only read. Anything else (POST, PUT, ...) changes data.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class LoginRequired(Exception):
    """Raised when a page needs a signed-in, active user and there is none."""


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    """Run scrypt with the given settings; shared by hashing and checking."""
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)


def hash_password(password: str) -> str:
    """Turn a password into a string that is safe to store.

    A new random salt per password means two people with the same password get
    different hashes. The settings are stored with the hash so they can be
    raised later without breaking existing passwords.
    """
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against a stored hash.

    compare_digest takes the same time however many characters match, so the
    response time gives an attacker no hints.
    """
    try:
        algorithm, n, r, p, salt_hex, digest_hex = stored_hash.split("$")
        if algorithm != "scrypt":
            return False
        digest = _scrypt(password, bytes.fromhex(salt_hex), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(digest, bytes.fromhex(digest_hex))


@lru_cache(maxsize=1)
def _decoy_hash() -> str:
    """A hash to check against when the email is unknown (made once, then reused)."""
    return hash_password(secrets.token_hex(16))


def authenticate(email: str, password: str) -> sqlite3.Row | None:
    """Return the employee if the email and password match an active account.

    An unknown email still runs one scrypt check against a decoy hash, so a
    wrong email and a wrong password take the same time and nobody can find
    out which emails exist by timing the response.
    """
    employee = employees.find_by_email(email)
    password_ok = verify_password(password, employee["password_hash"] if employee else _decoy_hash())
    if employee is None or not password_ok or not employee["is_active"]:
        return None
    return employee


def log_in(request: Request, employee: sqlite3.Row) -> None:
    """Start a session for this employee.

    Clearing first means nothing from an earlier session survives the login.
    Only the id is stored: everything else is read fresh from the database.
    """
    request.session.clear()
    request.session["user_id"] = employee["id"]


def log_out(request: Request) -> None:
    """End the session by emptying the signed cookie."""
    request.session.clear()


def current_user(request: Request) -> sqlite3.Row:
    """Return the signed-in employee, read from the database on every request.

    Used as a FastAPI dependency by every protected page. Because the row is
    re-read each time, deactivating someone locks them out on their very next
    click, even though their cookie is still validly signed.
    """
    user_id = request.session.get("user_id")
    user = employees.find_by_id(user_id) if user_id else None
    if user is None or not user["is_active"]:
        request.session.clear()
        raise LoginRequired()
    return user


def require_role(*roles: str) -> Callable[[sqlite3.Row], sqlite3.Row]:
    """Build a dependency that lets in only users with one of the given roles.

    Usage: user = Depends(require_role("hr_admin", "manager")). The check runs
    on the server, so hiding a link in the page is never the only protection.
    """
    def check_role(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="You do not have access to this page.")
        return user
    return check_role


def redirect_to_login(request: Request, error: LoginRequired) -> RedirectResponse:
    """Send anyone who is not signed in to the login page instead of an error."""
    return RedirectResponse("/login", status_code=303)


def is_cross_site(request: Request) -> bool:
    """Tell whether a request was sent by a page on another website.

    Browsers add Sec-Fetch-Site and Origin headers that a web page cannot
    fake. If neither is present (curl, the test client), it is not a browser
    form on another site, so it is allowed.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        return True
    origin = request.headers.get("origin")
    if origin is None:
        return False
    return urlsplit(origin).netloc != request.headers.get("host")


async def reject_cross_site_posts(request: Request, call_next: Callable) -> Response:
    """Middleware: refuse any data-changing request that comes from another site.

    This stops a malicious page from submitting a hidden form to this app
    using a signed-in user's cookie (cross-site request forgery).
    """
    if request.method not in SAFE_METHODS and is_cross_site(request):
        return PlainTextResponse("Form posts from other sites are not allowed.", status_code=403)
    return await call_next(request)
