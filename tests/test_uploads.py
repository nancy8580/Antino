"""Tests for the shared upload checks: safe names, file types and sizes."""

import re

import pytest

from app import uploads
from app.documents import DocumentError


@pytest.mark.parametrize("sent, saved", [
    ("cv.pdf", "cv.pdf"),
    ("../../etc/passwd.pdf", "passwd.pdf"),
    ("C:\\Users\\asha\\My CV (final).PDF", "My_CV_final_.pdf"),
    (".hidden.txt", "hidden.txt"),
    ("con.pdf", "file_con.pdf"),
    ("LPT1.docx", "file_LPT1.docx"),
    ("résumé.docx", "r_sum_.docx"),
    ("", "file"),
    ("...", "file"),
])
def test_safe_name_keeps_uploads_inside_their_folder(sent, saved):
    assert uploads.safe_name(sent) == saved


def test_very_long_names_are_shortened_but_keep_their_type():
    name = uploads.safe_name("a" * 200 + ".pdf")
    assert name == "a" * uploads.MAX_NAME_CHARS + ".pdf"


@pytest.mark.parametrize("name, data, message", [
    ("photo.png", b"\x89PNG", "Only PDF, DOCX or TXT files can be uploaded as a resume."),
    ("cv.pdf", b"", "The file is empty."),
    ("cv.pdf", b"<html>", "cv.pdf is named .pdf but is not a real PDF file."),
    ("cv.docx", b"%PDF-1.7", "cv.docx is named .docx but is not a real Word (.docx) file."),
    ("cv.txt", b"text\x00with a zero byte", "cv.txt is named .txt but is not a real text file."),
])
def test_wrong_or_fake_files_are_refused(name, data, message):
    with pytest.raises(DocumentError, match=re.escape(message)):
        uploads.check_file(name, data, (".pdf", ".docx", ".txt"), "a resume")


def test_size_limit(monkeypatch):
    monkeypatch.setattr(uploads, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(DocumentError, match="the limit is"):
        uploads.check_file("cv.txt", b"x" * 11, (".txt",), "a resume")
    uploads.check_file("cv.txt", b"x" * 10, (".txt",), "a resume")     # exactly the limit is fine


def test_allowed_types_are_listed_in_plain_words():
    assert uploads.allowed_list((".pdf",)) == "PDF"
    assert uploads.allowed_list((".pdf", ".docx", ".txt")) == "PDF, DOCX or TXT"
