"""Checks and safe saving for files HR uploads (the policy, a job description, resumes).

One place for the rules, so every upload is checked the same way: a safe file
name, an allowed type confirmed by the file's content and not only its name,
a size limit, and a test read before the file replaces anything.
"""

import os
import re
from pathlib import Path

from app import config
from app.documents import DocumentError, read_pages

MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # 5 MB: far more than a text document needs
MAX_NAME_CHARS = 80
# The first bytes every real file of that type starts with. A .txt file has no
# signature; it only must not contain zero bytes, which text never does.
SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}
TYPE_LABELS = {".pdf": "PDF", ".docx": "Word (.docx)", ".txt": "text"}
# Names Windows keeps for devices: a file called con.pdf cannot be created there.
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)),
                    *(f"LPT{n}" for n in range(1, 10))}


def safe_name(filename: str) -> str:
    """Turn the name the browser sent into a plain file name that is safe on every system.

    Drops any folder part (both / and \\), keeps only letters, digits, dot,
    dash and underscore, and avoids hidden names and Windows device names, so
    an upload can never be written outside its folder.
    """
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    stem, dot, suffix = name.rpartition(".")
    if not dot:
        stem, suffix = name, ""
    stem = stem[:MAX_NAME_CHARS] or "file"
    if stem.upper() in WINDOWS_RESERVED:
        stem = f"file_{stem}"
    return f"{stem}.{suffix.lower()}" if suffix else stem


def allowed_list(allowed: tuple[str, ...]) -> str:
    """Write the allowed types for a message: "PDF", or "PDF, DOCX or TXT"."""
    labels = [suffix.lstrip(".").upper() for suffix in allowed]
    return labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} or {labels[-1]}"


def check_file(filename: str, data: bytes, allowed: tuple[str, ...], what: str) -> None:
    """Refuse a file of the wrong type, an empty or too large file, or one whose content does not match its name.

    The browser's own "content type" label is not trusted, because the sender
    chooses it; the file's first bytes are checked instead.
    """
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed:
        raise DocumentError(f"Only {allowed_list(allowed)} files can be uploaded as {what}.")
    if not data:
        raise DocumentError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError(f"The file is {len(data) / 1024 / 1024:.1f} MB; the limit is "
                            f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB.")
    signature = SIGNATURES.get(suffix)
    if (signature and not data.startswith(signature)) or (suffix == ".txt" and b"\x00" in data):
        raise DocumentError(f"{filename} is named {suffix} but is not a real {TYPE_LABELS[suffix]} file.")


def save_if_readable(filename: str, data: bytes, destination: Path) -> list[str]:
    """Save an upload only if its text can be read; return its pages.

    The file is first written to a holding folder under its own safe name (so
    any message names the file HR chose) and read back. Only then does
    os.replace move it into place in one step, so a scanned or damaged file
    never replaces a good one.
    """
    holding = config.data_dir() / "upload-check"
    holding.mkdir(exist_ok=True)
    temporary = holding / safe_name(filename)
    temporary.write_bytes(data)
    try:
        pages = read_pages(temporary)
    except DocumentError:
        temporary.unlink()
        raise
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(temporary, destination)
    return pages
