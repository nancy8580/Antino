"""Which job description and resumes are screened, read into text with a fingerprint, and HR's uploads.

The samples live in seed/. HR's uploads go to data/screening/ (not in git):
an uploaded job description replaces the sample one, and uploaded resumes
replace the sample resumes, until HR goes back to the samples.

The fingerprint (SHA-256 of the file's bytes) is how saved results are matched
to files: if a file changes in any way, its fingerprint changes and its saved
result no longer applies.
"""

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

from app import config, uploads
from app.documents import SUPPORTED_SUFFIXES, DocumentError, read_pages

MAX_RESUMES = 10   # one AI call each, made while HR waits, so keep the batch small


@dataclass(frozen=True)
class ScreeningFile:
    """One file's name, fingerprint and text; a file that cannot be read has a problem instead of text."""

    name: str
    content_hash: str
    text: str
    problem: str | None


def upload_folder() -> Path:
    """Where HR's screening uploads are kept."""
    return config.data_dir() / "screening"


def uploaded_job_folder() -> Path:
    """Holds HR's job description (at most one file)."""
    return upload_folder() / "job"


def uploaded_resume_folder() -> Path:
    """Holds HR's uploaded resumes."""
    return upload_folder() / "resumes"


def documents_in(folder: Path) -> list[Path]:
    """Every PDF, DOCX or TXT file in a folder, in name order so the table's columns stay put."""
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir()
                  if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES)


def uses_uploaded_job() -> bool:
    """Tell the page whether HR's job description is in use instead of the sample."""
    return bool(documents_in(uploaded_job_folder()))


def uses_uploaded_resumes() -> bool:
    """Tell the page whether HR's resumes are in use instead of the samples."""
    return bool(documents_in(uploaded_resume_folder()))


def job_path() -> Path:
    """The job description in use: HR's upload if there is one, otherwise the sample."""
    uploaded = documents_in(uploaded_job_folder())
    return uploaded[0] if uploaded else config.seed_dir() / "job_description.pdf"


def resume_paths() -> list[Path]:
    """The resumes in use: HR's uploads if there are any, otherwise the samples."""
    return documents_in(uploaded_resume_folder()) or documents_in(config.seed_dir() / "resumes")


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


def save_job(filename: str, data: bytes) -> str:
    """Check and save HR's job description, replacing the one in use; return the saved name.

    The new file is saved before the old one is removed, so there is always a
    job description.
    """
    uploads.check_file(filename, data, SUPPORTED_SUFFIXES, "the job description")
    destination = uploaded_job_folder() / uploads.safe_name(filename)
    uploads.save_if_readable(filename, data, destination)
    for old in documents_in(uploaded_job_folder()):
        if old != destination:
            old.unlink()
    return destination.name


def save_resume(filename: str, data: bytes) -> str:
    """Check and save one resume; return the saved name. A file with the same name is replaced."""
    destination = uploaded_resume_folder() / uploads.safe_name(filename)
    existing = documents_in(uploaded_resume_folder())
    if destination not in existing and len(existing) >= MAX_RESUMES:
        raise DocumentError(f"At most {MAX_RESUMES} resumes can be screened at once; remove one first.")
    uploads.check_file(filename, data, SUPPORTED_SUFFIXES, "a resume")
    uploads.save_if_readable(filename, data, destination)
    return destination.name


def remove_resume(name: str) -> None:
    """Delete one uploaded resume, found by exact name among the uploads (never a path HR typed)."""
    for path in documents_in(uploaded_resume_folder()):
        if path.name == name:
            path.unlink()
            return
    raise DocumentError(f"{name} is not one of the uploaded resumes.")


def reset_to_samples() -> None:
    """Delete HR's uploads so the sample job description and resumes are used again."""
    shutil.rmtree(upload_folder(), ignore_errors=True)
