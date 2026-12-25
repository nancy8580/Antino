"""The only file that talks to a language model.

It sends one chat request to an OpenAI-compatible endpoint (Groq by default),
asks for a JSON answer and returns it as a dict. Everything that can go wrong
becomes an LLMError whose message is safe to show a user: it never contains
the API key.
"""

import json
import time
from collections.abc import Callable

import httpx2

from app import config

TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 3            # one try plus two retries after "429 Too Many Requests"
MAX_WAIT_SECONDS = 10       # never wait longer than this between retries

DISABLED_MESSAGE = ("AI is disabled because no API key is set. To enable it, add LLM_API_KEY=your-key "
                    "to the .env file in the project folder and restart the app.")


class LLMError(Exception):
    """The AI request failed. The message is written for the user and never contains the key."""


class LLMDisabled(LLMError):
    """No API key is set, so the AI features are switched off."""


def is_enabled() -> bool:
    """Tell pages whether to offer the AI features or explain how to enable them."""
    return config.llm_settings() is not None


def redact(text: str, secret: str) -> str:
    """Replace every copy of the key in a text, in case a provider echoes it back."""
    return text.replace(secret, "[hidden]") if secret else text


def retry_wait(response: httpx2.Response, attempt: int) -> float:
    """How long to wait after a 429: the provider's Retry-After if given, else 2, 4 ... seconds."""
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        wait = 2.0 * attempt
    return min(max(wait, 0.0), MAX_WAIT_SECONDS)


def provider_message(response: httpx2.Response, secret: str) -> str:
    """Pull the provider's own short error text out of a failed response, with the key removed."""
    try:
        message = str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return ""
    return redact(message, secret)[:200]


def error_for_status(response: httpx2.Response, settings: config.LLMSettings) -> LLMError:
    """Turn a failed HTTP status into a clear message for the user."""
    status = response.status_code
    if status in (401, 403):
        return LLMError("The AI provider refused the API key. Check LLM_API_KEY in .env "
                        "(no quotes or spaces) and restart the app.")
    if status == 429:
        return LLMError("The AI provider's rate limit was reached. Wait a minute and try again.")
    if status >= 500:
        return LLMError(f"The AI provider had a problem on its side (error {status}). Try again shortly.")
    detail = provider_message(response, settings.api_key)
    return LLMError(f"The AI provider could not handle the request (error {status})."
                    + (f" It said: {detail}" if detail else "")
                    + f" Check LLM_MODEL ({settings.model}) and LLM_BASE_URL.")


def post_once(client: httpx2.Client, settings: config.LLMSettings, body: dict) -> httpx2.Response:
    """Make one request, turning network failures into clear messages."""
    try:
        return client.post(f"{settings.base_url}/chat/completions", json=body,
                           headers={"Authorization": f"Bearer {settings.api_key}"})
    except httpx2.TimeoutException:
        raise LLMError(f"The AI provider did not answer within {TIMEOUT_SECONDS} seconds. Try again.") from None
    except httpx2.TransportError:
        raise LLMError(f"Could not reach the AI provider at {settings.base_url}. "
                       f"Check the internet connection and LLM_BASE_URL.") from None


def send(settings: config.LLMSettings, body: dict, transport: httpx2.BaseTransport | None,
         sleep: Callable[[float], None]) -> httpx2.Response:
    """POST the request, waiting and retrying when the provider answers 429; return the success."""
    with httpx2.Client(timeout=TIMEOUT_SECONDS, transport=transport) as client:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = post_once(client, settings, body)
            if response.status_code != 429 or attempt == MAX_ATTEMPTS:
                break
            sleep(retry_wait(response, attempt))
    if response.status_code >= 400:
        raise error_for_status(response, settings)
    return response


def read_json_answer(response: httpx2.Response) -> dict:
    """Get the model's JSON object out of the provider's reply.

    Some models wrap JSON in extra text or ```json fences, so if the whole text
    is not JSON the part from the first "{" to the last "}" is tried.
    """
    unreadable = LLMError("The AI's answer could not be read. Try asking again.")
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise unreadable from None
    if not isinstance(text, str):
        raise unreadable
    for candidate in (text, text[text.find("{"):text.rfind("}") + 1]):
        try:
            answer = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(answer, dict):
            return answer
    raise unreadable


def ask_json(system_prompt: str, user_content: str, *, transport: httpx2.BaseTransport | None = None,
             sleep: Callable[[float], None] = time.sleep) -> dict:
    """Send one system prompt and one user message; return the model's JSON answer as a dict.

    temperature 0 asks for the same answer every time; response_format asks for
    JSON. transport and sleep exist only so tests can fake the network and the
    waiting; the app always uses the real ones.
    """
    settings = config.llm_settings()
    if settings is None:
        raise LLMDisabled(DISABLED_MESSAGE)
    body = {
        "model": settings.model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    return read_json_answer(send(settings, body, transport, sleep))
