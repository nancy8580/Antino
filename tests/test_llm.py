"""Tests for the LLM client. The network is always faked with httpx2.MockTransport."""

import json

import httpx2
import pytest

from app import config, llm

KEY = "gsk_test_secret_key_123"


@pytest.fixture
def with_key(monkeypatch):
    """Set a pretend API key (the real network is blocked by conftest anyway)."""
    monkeypatch.setenv("LLM_API_KEY", KEY)


def reply(content: str, status: int = 200, headers: dict | None = None) -> httpx2.Response:
    """A provider response in the OpenAI chat format."""
    return httpx2.Response(status, json={"choices": [{"message": {"content": content}}]}, headers=headers)


def fake_provider(*responses: httpx2.Response | Exception) -> tuple[httpx2.MockTransport, list]:
    """A transport that answers with the given responses in order, and records each request."""
    seen: list[httpx2.Request] = []
    queue = list(responses)

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return httpx2.MockTransport(handle), seen


def ask(transport, sleeps: list | None = None) -> dict:
    waits = sleeps if sleeps is not None else []
    return llm.ask_json("system rules", "user data", transport=transport, sleep=waits.append)


# --- settings and the disabled state ---------------------------------------------------

def test_no_key_means_disabled_with_instructions():
    assert not llm.is_enabled()
    with pytest.raises(llm.LLMDisabled, match="add LLM_API_KEY=your-key to the .env file"):
        llm.ask_json("system", "user")


def test_defaults_are_groq_and_gpt_oss(with_key):
    settings = config.llm_settings()
    assert settings.base_url == "https://api.groq.com/openai/v1"
    assert settings.model == "openai/gpt-oss-120b"


def test_settings_never_print_the_key(with_key):
    assert KEY not in repr(config.llm_settings())


def test_base_url_and_model_can_be_changed(with_key, monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    settings = config.llm_settings()
    assert (settings.base_url, settings.model) == ("https://example.test/v1", "some-model")


# --- a good request ------------------------------------------------------------------------

def test_good_answer_is_returned_as_a_dict(with_key):
    transport, seen = fake_provider(reply('{"answerable": true, "answer": "12 days"}'))
    assert ask(transport) == {"answerable": True, "answer": "12 days"}
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}
    assert body["model"] == "openai/gpt-oss-120b"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_json_wrapped_in_extra_text_is_still_read(with_key):
    transport, _ = fake_provider(reply('Here you go:\n```json\n{"answer": "yes"}\n```'))
    assert ask(transport) == {"answer": "yes"}


# --- rate limits ------------------------------------------------------------------------------

def test_rate_limit_waits_and_retries(with_key):
    transport, seen = fake_provider(httpx2.Response(429, headers={"retry-after": "3"}),
                                    httpx2.Response(429), reply('{"ok": true}'))
    waits: list[float] = []
    assert ask(transport, waits) == {"ok": True}
    assert len(seen) == 3
    assert waits == [3.0, 4.0]  # the provider's Retry-After, then 2 x attempt


def test_long_retry_after_is_capped(with_key):
    transport, _ = fake_provider(httpx2.Response(429, headers={"retry-after": "120"}), reply("{}"))
    waits: list[float] = []
    ask(transport, waits)
    assert waits == [llm.MAX_WAIT_SECONDS]


def test_rate_limit_that_does_not_clear_gives_a_clear_message(with_key):
    transport, seen = fake_provider(*[httpx2.Response(429)] * llm.MAX_ATTEMPTS)
    with pytest.raises(llm.LLMError, match="rate limit was reached. Wait a minute"):
        ask(transport)
    assert len(seen) == llm.MAX_ATTEMPTS


# --- other failures, and the key never appearing in a message ---------------------------------

FAILURES = [
    (httpx2.Response(401, json={"error": {"message": f"Invalid API Key {KEY}"}}), "refused the API key"),
    (httpx2.Response(503), "had a problem on its side (error 503)"),
    (httpx2.Response(404, json={"error": {"message": f"model not found for key {KEY}"}}),
     "could not handle the request (error 404). It said: model not found for key [hidden]"),
    (httpx2.ConnectError("no route to host"), "Could not reach the AI provider at https://api.groq.com"),
    (httpx2.ReadTimeout("slow"), "did not answer within 30 seconds"),
    (reply("I am not JSON at all"), "answer could not be read"),
    (reply("[1, 2, 3]"), "answer could not be read"),
    (httpx2.Response(200, text="<html>gateway page</html>"), "answer could not be read"),
]


@pytest.mark.parametrize("failure, message", FAILURES)
def test_each_failure_has_a_clear_message_without_the_key(with_key, failure, message):
    transport, _ = fake_provider(failure)
    with pytest.raises(llm.LLMError) as caught:
        ask(transport)
    assert message in str(caught.value)
    assert KEY not in str(caught.value)


def test_redact_hides_every_copy_of_the_key():
    assert llm.redact(f"{KEY} and again {KEY}", KEY) == "[hidden] and again [hidden]"


def test_tests_cannot_reach_the_real_network(with_key):
    """The conftest guard stops a request that forgot to use a fake transport."""
    with pytest.raises(AssertionError, match="real network"):
        llm.ask_json("system", "user")
