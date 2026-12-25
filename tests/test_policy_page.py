"""Tests for the policy assistant page, the disabled state and HR's policy upload. The model is faked."""

import pytest
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from app import config, llm, uploads
from app.services import policy_files

SANA = "sana.qureshi@northwind.example"    # HR admin
KAVYA = "kavya.raman@northwind.example"    # manager
RITU = "ritu.saxena@northwind.example"     # employee
CASUAL_QUOTE = "Each employee earns 12 days of casual leave per year"


def policy_pdf(headings_and_text: list[tuple[str, str]]) -> bytes:
    """Build a small policy PDF in memory."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for heading, text in headings_and_text:
        # new_x/new_y move back to the left margin; otherwise the next cell has no room.
        pdf.multi_cell(0, 7, heading, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.multi_cell(0, 6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    return bytes(pdf.output())


@pytest.fixture
def fake_ai(monkeypatch):
    """Turn AI on with a pretend key and replace the model; returns a dict to set its reply."""
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    state = {"reply": {}, "sent": []}

    def fake_ask_json(system_prompt, user_content, **kwargs):
        state["sent"].append(user_content)
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        return state["reply"]

    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    return state


def ask(client, question: str):
    return client.post("/policy/ask", data={"question": question})


# --- who can open it, and the disabled state --------------------------------------------------

@pytest.mark.parametrize("email", [SANA, KAVYA, RITU])
def test_every_role_can_open_the_assistant(log_in_as, email):
    page = log_in_as(email).get("/policy")
    assert page.status_code == 200
    assert '<a href="/policy" aria-current="page">Policy assistant</a>' in page.text


def test_without_a_key_the_page_says_ai_is_disabled_and_how_to_enable_it(log_in_as):
    page = log_in_as(RITU).get("/policy").text
    assert "AI disabled" in page
    assert "add LLM_API_KEY=your-key to the .env file" in page
    assert "<textarea" in page and "disabled" in page
    assert "2. Leave" in page          # the policy can still be read


def test_without_a_key_asking_explains_instead_of_crashing(log_in_as):
    response = ask(log_in_as(RITU), "How much casual leave do I get?")
    assert response.status_code == 400
    assert "AI is disabled because no API key is set" in response.text


def test_without_a_key_the_rest_of_the_portal_works(log_in_as):
    client = log_in_as(RITU)
    for page in ["/", "/leave", "/attendance", "/employees/19"]:
        assert client.get(page).status_code in (200, 303)


def test_login_is_needed(client):
    response = client.get("/policy", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


# --- asking -----------------------------------------------------------------------------------------

def test_checked_answer_is_shown_with_section_and_quote(log_in_as, fake_ai):
    fake_ai["reply"] = {"answerable": True, "answer": "You earn 12 days a year.", "section": "2",
                        "quote": CASUAL_QUOTE}
    page = ask(log_in_as(RITU), "How much casual leave do I get?").text
    assert "You earn 12 days a year." in page
    assert "Section 2: Leave" in page
    assert f'<blockquote class="policy-quote">{CASUAL_QUOTE}</blockquote>' in page
    assert "How much casual leave do I get?</textarea>" in page     # the question stays in the box


def test_invented_quote_shows_i_dont_know(log_in_as, fake_ai):
    fake_ai["reply"] = {"answerable": True, "answer": "You get 30 days.", "section": "2",
                        "quote": "Each employee earns 30 days of casual leave per year"}
    page = ask(log_in_as(RITU), "How much casual leave do I get?").text
    assert "I don&#39;t know. The policy does not cover this." in page
    answer_box = page.split("Answer</h2>")[1].split("The policy in use")[0]
    assert "30 days" not in answer_box


def test_unanswerable_question_shows_i_dont_know(log_in_as, fake_ai):
    fake_ai["reply"] = {"answerable": False, "answer": "", "section": "", "quote": ""}
    page = ask(log_in_as(KAVYA), "Do we get free lunch?").text
    assert "I don&#39;t know. The policy does not cover this." in page


def test_rate_limit_message_is_shown(log_in_as, fake_ai):
    fake_ai["reply"] = llm.LLMError("The AI provider's rate limit was reached. Wait a minute and try again.")
    response = ask(log_in_as(RITU), "How much casual leave do I get?")
    assert response.status_code == 400
    assert "rate limit was reached" in response.text


def test_too_long_question_is_refused_and_kept(log_in_as, fake_ai):
    response = ask(log_in_as(RITU), "a" * 301)
    assert response.status_code == 400
    assert "Question must be 300 characters or fewer (it has 301)." in response.text
    assert fake_ai["sent"] == []       # nothing was sent to the model


def test_answer_text_from_the_model_is_escaped(log_in_as, fake_ai):
    fake_ai["reply"] = {"answerable": True, "answer": "<script>alert(1)</script> 12 days.",
                        "section": "2", "quote": CASUAL_QUOTE}
    page = ask(log_in_as(RITU), "How much casual leave do I get?").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# --- HR replaces the policy ---------------------------------------------------------------------------

def upload(client, name: str, data: bytes):
    return client.post("/policy/upload", files={"policy_file": (name, data, "application/pdf")})


def test_hr_uploads_a_policy_that_is_then_used(log_in_as, fake_ai):
    client = log_in_as(SANA)
    data = policy_pdf([("1. Holidays", "Staff get 20 days of paid holiday every year."),
                       ("2. Pets", "Dogs may come to the office on Fridays.")])
    page = upload(client, "our-policy.pdf", data).text
    assert "New policy in use: our-policy.pdf, 2 sections found." in page
    assert "A policy uploaded by HR." in page
    fake_ai["reply"] = {"answerable": True, "answer": "On Fridays.", "section": "2",
                        "quote": "Dogs may come to the office on Fridays."}
    answer = ask(client, "Can I bring my dog?").text
    assert "Section 2: Pets" in answer
    assert '"Pets"' in fake_ai["sent"][0]


def test_hr_can_go_back_to_the_sample_policy(log_in_as):
    client = log_in_as(SANA)
    upload(client, "p.pdf", policy_pdf([("1. Pets", "Dogs may come to the office on Fridays.")]))
    page = client.post("/policy/reset").text
    assert "The sample policy is in use again." in page
    assert not policy_files.is_uploaded()
    assert "2. Leave" in page


@pytest.mark.parametrize("name, data, message", [
    ("policy.docx", b"PK\x03\x04 a word file", "Only PDF files can be uploaded"),
    ("policy.pdf", b"", "The file is empty."),
    ("policy.pdf", b"<html>not a pdf</html>", "is named .pdf but is not a real PDF file"),
    ("policy.pdf", b"%PDF-1.7 then garbage that is not a pdf", "policy.pdf is not a readable PDF."),
])
def test_bad_uploads_are_refused_and_the_old_policy_kept(log_in_as, name, data, message):
    page = upload(log_in_as(SANA), name, data).text
    assert message in page
    assert not policy_files.is_uploaded()
    assert not list((config.data_dir() / "upload-check").glob("*"))   # no leftover temporary file


def test_too_big_upload_is_refused(log_in_as, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_UPLOAD_BYTES", 1024)
    data = policy_pdf([("1. Long", "word " * 2000)])
    page = upload(log_in_as(SANA), "big.pdf", data).text
    assert "the limit is" in page
    assert not policy_files.is_uploaded()


def test_pdf_with_no_text_is_refused(log_in_as):
    pdf = FPDF()
    pdf.add_page()
    page = upload(log_in_as(SANA), "scan.pdf", bytes(pdf.output())).text
    assert "scan.pdf contains no text that can be read (a scanned image needs OCR" in page


@pytest.mark.parametrize("email", [KAVYA, RITU])
def test_only_hr_can_upload_or_reset(log_in_as, email):
    client = log_in_as(email)
    data = policy_pdf([("1. Pets", "Dogs may come to the office on Fridays.")])
    assert upload(client, "p.pdf", data).status_code == 403
    assert client.post("/policy/reset").status_code == 403
    assert not policy_files.is_uploaded()
    assert "Replace the policy" not in client.get("/policy").text
