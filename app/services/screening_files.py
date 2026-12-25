"""Which job description and resumes are screened, read into text with a fingerprint.

The fingerprint (SHA-256 of the file's bytes) is how saved results are matched
to files: if a file changes in any way, its fingerprint changes and its saved
result no longer applies.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app import config
from app.documents import SUPPORTED_SUFFIXES, DocumentError, read_pages


@dataclass(frozen=True)
class ScreeningFile:
    """One file's name, fingerprint and text; a file that cannot be read has a problem instead of text."""

    name: str
    content_hash: str
    text: str
    problem: str | None


def job_path() -> Path:
    """The job description in use."""
    return config.seed_dir() / "job_description.pdf"


def resume_folder() -> Path:
    """The folder of resumes in use."""
    return config.seed_dir() / "resumes"


def resume_paths() -> list[Path]:
    """Every PDF, DOCX or TXT file in the resume folder, in name order so the table's columns stay put."""
    folder = resume_folder()
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir()
                  if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES)


def load(path: Path) -> ScreeningFile:
    """Read one file. A file that cannot be read is still listed, with the reason, so HR can see it."""
    content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        text = "\n".join(read_pages(path))
    except DocumentError as error:
        return ScreeningFile(path.name, content_hash, "", str(error))
    return ScreeningFile(path.name, content_hash, text, None)


def load_job() -> ScreeningFile:
    """Read the job description; screening cannot start without a readable one."""
    path = job_path()
    if not path.exists():
        raise DocumentError("No job description was found.")
    job = load(path)
    if job.problem:
        raise DocumentError(f"The job description could not be read: {job.problem}")
    return job


def load_resumes() -> list[ScreeningFile]:
    """Read every resume in use."""
    return [load(path) for path in resume_paths()]
