"""Which policy file is in use, and HR's uploaded replacement.

The sample policy lives in seed/policy.pdf. An uploaded policy is saved as
data/policy.pdf (data/ is not in git) and is used instead until HR resets it.
"""

import os
from pathlib import Path

from app import config
from app.documents import DocumentError, Section, read_pages, split_sections

MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # 5 MB: far more than a text policy needs
PDF_SIGNATURE = b"%PDF-"            # every real PDF file starts with these bytes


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


def check_upload(filename: str, data: bytes) -> None:
    """Refuse anything that is not a reasonably sized, real PDF.

    The file name must end in .pdf and the content must start with the PDF
    signature. The browser's own "content type" label is not trusted, because
    the sender chooses it.
    """
    if not filename.lower().endswith(".pdf"):
        raise DocumentError("Only PDF files can be uploaded as the policy.")
    if not data:
        raise DocumentError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError(f"The file is {len(data) / 1024 / 1024:.1f} MB; the limit is "
                            f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB.")
    if not data.startswith(PDF_SIGNATURE):
        raise DocumentError(f"{filename} is named .pdf but is not a real PDF file.")


def save_upload(filename: str, data: bytes) -> list[Section]:
    """Check and save HR's policy, replacing the one in use only if it can be read.

    The file is written under a temporary name and read back first; only a
    readable policy replaces the current one (os.replace swaps it in one step),
    so a bad upload never leaves the assistant without a policy.
    """
    check_upload(filename, data)
    temporary = uploaded_path().with_name("policy-upload.tmp.pdf")
    temporary.write_bytes(data)
    try:
        sections = split_sections(read_pages(temporary))
    except DocumentError:
        temporary.unlink()
        raise DocumentError(f"{filename} could not be read as a policy: it has no text a "
                            f"computer can read, or the PDF is damaged.") from None
    os.replace(temporary, uploaded_path())
    return sections


def reset_to_sample() -> None:
    """Remove HR's upload so the sample policy is used again."""
    uploaded_path().unlink(missing_ok=True)
