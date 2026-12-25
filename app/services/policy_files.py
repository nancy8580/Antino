"""Which policy file is in use, and HR's uploaded replacement.

The sample policy lives in seed/policy.pdf. An uploaded policy is saved as
data/policy.pdf (data/ is not in git) and is used instead until HR resets it.
"""

from pathlib import Path

from app import config, uploads
from app.documents import DocumentError, Section, read_pages, split_sections


def sample_path() -> Path:
    """The sample policy that ships with the app."""
    return config.seed_dir() / "policy.pdf"


def uploaded_path() -> Path:
    """Where HR's uploaded policy is kept."""
    return config.data_dir() / "policy.pdf"


def is_uploaded() -> bool:
    """Tell the page whether HR's upload is in use, so it can offer to go back to the sample."""
    return uploaded_path().exists()


def current_path() -> Path:
    """The policy in use: HR's upload if there is one, otherwise the sample."""
    return uploaded_path() if is_uploaded() else sample_path()


def current_sections() -> list[Section]:
    """Read the policy in use and split it into sections.

    Read fresh on each question: a few pages take a fraction of a second, and an
    upload then takes effect at once with no cache to clear.
    """
    path = current_path()
    if not path.exists():
        raise DocumentError("No policy file was found. HR can upload one on this page.")
    return split_sections(read_pages(path))


def save_upload(filename: str, data: bytes) -> list[Section]:
    """Check and save HR's policy; it replaces the one in use only if its text can be read.

    A bad upload never leaves the assistant without a policy (see
    uploads.save_if_readable).
    """
    uploads.check_file(filename, data, (".pdf",), "the policy")
    return split_sections(uploads.save_if_readable(filename, data, uploaded_path()))


def reset_to_sample() -> None:
    """Remove HR's upload so the sample policy is used again."""
    uploaded_path().unlink(missing_ok=True)
