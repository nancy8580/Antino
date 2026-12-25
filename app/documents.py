"""Read text out of PDF, DOCX and TXT files, and split a policy into numbered sections.

Pure file reading: no database and no web code, so the policy assistant and
(later) resume screening can share it.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.exceptions import RuleError

SUPPORTED_SUFFIXES = (".pdf", ".docx", ".txt")

# A top-level heading on its own line: "2. Leave", "2 Leave", "Section 2: Leave".
# The title must start with a capital letter, be short, and not end with a full
# stop, so ordinary sentences and "2.1 ..." paragraphs are not mistaken for one.
HEADING = re.compile(r"^(?i:section\s+)?(\d{1,2})[.:)]?\s+([A-Z][^\n]{0,59})$")


class DocumentError(RuleError):
    """The file cannot be read. The message is written for the user."""


@dataclass(frozen=True)
class Section:
    """One numbered part of a document."""

    number: str
    title: str
    text: str


def read_pdf(path: Path) -> list[str]:
    """Return the text of each page of a PDF."""
    unreadable = DocumentError(f"{path.name} is not a readable PDF.")
    try:
        reader = PdfReader(path)
    except (PdfReadError, OSError, ValueError):
        raise unreadable from None
    if reader.is_encrypted:
        raise DocumentError(f"{path.name} is password-protected, so its text cannot be read.")
    try:
        return [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError):
        raise unreadable from None


def read_docx(path: Path) -> list[str]:
    """Return a Word document's paragraphs as one page of text (Word files have no fixed pages)."""
    try:
        document = docx.Document(str(path))
    except Exception:  # python-docx raises several unrelated error types for a broken file
        raise DocumentError(f"{path.name} is not a readable Word (.docx) file.") from None
    return ["\n".join(paragraph.text for paragraph in document.paragraphs)]


def read_txt(path: Path) -> list[str]:
    """Return a text file as one page. utf-8-sig also accepts the marker Notepad adds."""
    try:
        return [path.read_text(encoding="utf-8-sig")]
    except UnicodeDecodeError:
        raise DocumentError(f"{path.name} is not a UTF-8 text file.") from None


def read_pages(path: Path) -> list[str]:
    """Return a document's text page by page, refusing types we cannot read and empty files."""
    readers = {".pdf": read_pdf, ".docx": read_docx, ".txt": read_txt}
    reader = readers.get(path.suffix.lower())
    if reader is None:
        raise DocumentError(f"{path.name}: only PDF, DOCX and TXT files can be read.")
    pages = reader(path)
    if not any(page.strip() for page in pages):
        raise DocumentError(f"{path.name} contains no text that can be read "
                            f"(a scanned image needs OCR, which this app does not do).")
    return pages


def find_heading(line: str, expected_number: int) -> tuple[str, str] | None:
    """Return (number, title) if this line is the next heading, otherwise None.

    Only the next number in sequence counts (1, 2, 3 ...), so most numbered
    lists inside a section ("1. Bring your laptop" in section 4) are not taken
    for a heading. A list item that happens to carry the next section number
    and a capitalised title still is: plain text cannot tell the two apart.
    """
    match = HEADING.match(line.strip())
    if not match or int(match.group(1)) != expected_number:
        return None
    title = match.group(2).strip()
    if title.endswith("."):
        return None
    return match.group(1), title


def split_by_headings(text: str) -> list[Section]:
    """Split text at numbered headings. Text before heading 1 becomes section 0, "Introduction"."""
    sections: list[Section] = []
    number, title, lines = "0", "Introduction", []
    for line in text.splitlines():
        heading = find_heading(line, expected_number=int(number) + 1)
        if heading is None:
            lines.append(line)
            continue
        sections.append(Section(number, title, "\n".join(lines).strip()))
        (number, title), lines = heading, []
    sections.append(Section(number, title, "\n".join(lines).strip()))
    return [section for section in sections if section.text or section.number != "0"]


def split_sections(pages: list[str]) -> list[Section]:
    """Split a document into numbered sections by heading, or into pages if it has no headings."""
    sections = split_by_headings("\n".join(pages))
    if any(section.number != "0" for section in sections):
        return sections
    return [Section(str(index), f"Page {index}", page.strip())
            for index, page in enumerate(pages, start=1) if page.strip()]
