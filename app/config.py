"""Settings for the app, read from environment variables and the local .env file."""

import os
import secrets
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Values already set in the real environment win over values in .env.
load_dotenv(PROJECT_ROOT / ".env")


def data_dir() -> Path:
    """Return the folder for runtime files, creating it if needed.

    Exists so the database and session secret live outside the code, in a folder
    git ignores. HRMS_DATA_DIR lets tests point it at a throwaway folder.
    """
    path = Path(os.getenv("HRMS_DATA_DIR") or PROJECT_ROOT / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def seed_dir() -> Path:
    """Return the folder the first-run data is loaded from.

    Exists so the sample files can be swapped for real ones (HRMS_SEED_DIR)
    without touching the code, and so tests can load their own small files.
    """
    return Path(os.getenv("HRMS_SEED_DIR") or PROJECT_ROOT / "seed")


def today() -> date:
    """Return today's date, or the date in HRMS_TODAY if it is set.

    Exists so every date rule asks one place for "today", which lets tests and
    demos pretend it is a different day.
    """
    override = os.getenv("HRMS_TODAY", "").strip()
    if not override:
        return date.today()
    try:
        return datetime.strptime(override, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"HRMS_TODAY must look like YYYY-MM-DD, got {override!r}") from None


def session_secret() -> str:
    """Return the key that signs session cookies, creating it on first run.

    Exists so no secret is ever committed: each install generates its own random
    key into the data folder and reuses it, so logins survive a restart.
    """
    secret_file = data_dir() / "session_secret.txt"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return secret_file.read_text(encoding="utf-8").strip()
