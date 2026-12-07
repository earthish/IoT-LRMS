"""The only file that talks to an AI provider.

The rest of the app calls `generate_suggestion(system_prompt, user_prompt)` and
gets plain text back. Which provider and model are used comes from settings
(which read the .env file), so changing provider never touches the views.

Providers:
  gemini - Google Gemini over HTTPS (needs LLM_API_KEY)
  fake   - a canned answer, no network. For local development and demos.
"""

import requests
from django.conf import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Upper limit for the answer. Three short ideas need far less than this; the
# limit just stops a runaway answer (thinking tokens count towards it too).
MAX_OUTPUT_TOKENS = 1500


class LLMError(Exception):
    """The provider could not give us an answer."""


def _fake(system_prompt, user_prompt):
    """A fixed answer in Socrates' voice, so the page works without an API key."""
    return (
        "1. The Quiet Sentinel\n"
        "A motion sensor wakes a small board that sounds a buzzer when someone "
        "enters the room. Wire the sensor to one input pin and the buzzer to one "
        "output pin, then write ten lines of code.\n\n"
        "2. The Honest Thermometer\n"
        "A temperature and humidity sensor reports the room's air to your laptop "
        "every few seconds. It teaches how a sensor speaks to a board.\n\n"
        "What would you like to measure first?\n\n"
        "(This is a sample answer. Set LLM_PROVIDER=gemini in .env for real ones.)"
    )


def _gemini(system_prompt, user_prompt):
    if not settings.LLM_API_KEY:
        raise LLMError("LLM_API_KEY is empty. Set it in .env or use LLM_PROVIDER=fake.")

    body = {
        # Our rules go in the system instruction; the student's text only in the user turn.
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS},
    }
    try:
        response = requests.post(
            GEMINI_URL.format(model=settings.LLM_MODEL),
            # The key goes in a header, not the URL, so it never ends up in logs.
            headers={"x-goog-api-key": settings.LLM_API_KEY},
            json=body,
            timeout=settings.LLM_TIMEOUT,
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
    except requests.RequestException as error:
        raise LLMError(f"Gemini request failed: {error}") from error
    except (ValueError, KeyError, IndexError, TypeError) as error:
        # Not JSON, or no candidate (for example the answer was blocked).
        raise LLMError("Gemini sent a reply we could not read.") from error

    text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        raise LLMError("Gemini sent an empty answer.")
    return text


PROVIDERS = {
    "gemini": _gemini,
    "fake": _fake,
}


def generate_suggestion(system_prompt, user_prompt):
    """Ask the configured provider and return its answer as text.

    Raises LLMError when the provider fails; the caller decides what to show.
    """
    provider = PROVIDERS.get(settings.LLM_PROVIDER)
    if provider is None:
        raise LLMError(f"Unknown LLM_PROVIDER: {settings.LLM_PROVIDER!r}")
    return provider(system_prompt, user_prompt)
