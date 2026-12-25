"""Tests for reading PDF, DOCX and TXT files and splitting a policy into sections."""

from pathlib import Path

import docx
import pytest
from fpdf import FPDF

from app.attendance_rules import STATUS_LABELS
from app.documents import DocumentError, Section, read_pages, split_by_headings, split_sections

SAMPLE_POLICY = Path(__file__).resolve().parent.parent / "seed" / "policy.pdf"


def make_pdf(path: Path, pages: list[str]) -> Path:
    """Write a small PDF with one block of text per page."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=11)
    for text in pages:
        pdf.add_page()
        pdf.multi_cell(0, 6, text)
    pdf.output(str(path))
    return path


def test_sample_policy_attendance_section_matches_how_the_app_records_attendance():
    """The assistant quotes the policy, so the policy must describe the rules the app really enforces."""
    sections = {s.number: s for s in split_sections(read_pages(SAMPLE_POLICY))}
    attendance = " ".join(sections["3"].text.split())
    assert all(label in attendance for label in STATUS_LABELS.values())     # Present, Half-day, Absent
    assert "no check-in or check-out times" in attendance
    whole_policy = " ".join(s.text for s in sections.values()).lower()
    for old_wording in ("checking in", "checking out", "check in through", "with a check-in but"):
        assert old_wording not in whole_policy


# --- reading each file type --------------------------------------------------------------

def test_sample_policy_pdf_splits_into_its_ten_sections():
    sections = split_sections(read_pages(SAMPLE_POLICY))
    assert [s.number for s in sections] == [str(n) for n in range(11)]
    assert sections[0].title == "Introduction"
    assert (sections[2].number, sections[2].title) == ("2", "Leave")
    assert "credited at 1 day on the first" in sections[2].text
    assert sections[10].title == "IT Security"


def test_section_spanning_a_page_break_keeps_all_its_text():
    sections = {s.number: s for s in split_sections(read_pages(SAMPLE_POLICY))}
    notice = sections["8"].text  # heading at the foot of page 2, text on page 3
    assert "60 days for either side" in notice


def test_docx_is_read(tmp_path):
    document = docx.Document()
    document.add_heading("1. Leave", level=1)
    document.add_paragraph("Everyone gets 12 days of casual leave.")
    document.add_heading("2. Expenses", level=1)
    document.add_paragraph("Claims are paid monthly.")
    path = tmp_path / "policy.docx"
    document.save(path)
    sections = split_sections(read_pages(path))
    assert [(s.number, s.title) for s in sections] == [("1", "Leave"), ("2", "Expenses")]
    assert sections[0].text == "Everyone gets 12 days of casual leave."


def test_txt_is_read_including_a_notepad_marker(tmp_path):
    path = tmp_path / "policy.txt"
    path.write_text("Section 1: Hours\nWork starts at 9.\n", encoding="utf-8-sig")
    assert split_sections(read_pages(path)) == [Section("1", "Hours", "Work starts at 9.")]


def test_pdf_without_headings_falls_back_to_pages(tmp_path):
    path = make_pdf(tmp_path / "plain.pdf", ["Everyone works hard here.", "Lunch is at one o'clock."])
    sections = split_sections(read_pages(path))
    assert [(s.number, s.title) for s in sections] == [("1", "Page 1"), ("2", "Page 2")]
    assert "Lunch is at one" in sections[1].text


# --- refusals ------------------------------------------------------------------------------

def test_unsupported_type_is_refused(tmp_path):
    path = tmp_path / "policy.rtf"
    path.write_text("text", encoding="utf-8")
    with pytest.raises(DocumentError, match="only PDF, DOCX and TXT"):
        read_pages(path)


def test_file_that_is_not_really_a_pdf_is_refused(tmp_path):
    path = tmp_path / "fake.pdf"
    path.write_text("this is just text pretending", encoding="utf-8")
    with pytest.raises(DocumentError, match="not a readable PDF"):
        read_pages(path)


def test_pdf_with_no_text_is_refused(tmp_path):
    path = make_pdf(tmp_path / "blank.pdf", [""])
    with pytest.raises(DocumentError, match="contains no text"):
        read_pages(path)


def test_broken_docx_is_refused(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip file")
    with pytest.raises(DocumentError, match="not a readable Word"):
        read_pages(path)


# --- what counts as a heading ----------------------------------------------------------------

def test_paragraph_numbers_and_sentences_are_not_headings():
    text = "1. Leave\n1.1 Casual leave is 12 days.\n2 days are added in June.\n2. Expenses\nPaid monthly."
    sections = split_by_headings(text)
    assert [(s.number, s.title) for s in sections] == [("1", "Leave"), ("2", "Expenses")]
    assert "2 days are added in June." in sections[0].text


def test_numbered_list_inside_a_later_section_is_not_a_heading():
    text = "1. Joining\nWelcome.\n2. Leaving\nBefore you go:\n1. Return Laptop\n2. Hand Over Work\n"
    sections = split_by_headings(text)
    assert [s.title for s in sections] == ["Joining", "Leaving"]
    assert "1. Return Laptop\n2. Hand Over Work" in sections[1].text
