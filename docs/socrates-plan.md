# Socrates: build plan and decisions

Written on 2026-12-02 so the work can continue on another machine. Read `CLAUDE.md` first (project rules), then this file. Built on 2026-12-07 on the `socrates` branch. It works with the `fake` provider and with a real Gemini key (`gemini-3.5-flash-lite`), and has been tried in a browser. The prompt was tuned after the first real answers (see "Persona and prompt rules").

- **Owner:** Prithvish. Do not build this if someone else has taken it; check the table in `CLAUDE.md`.
- **Branch:** create `socrates` from an up-to-date `main`. Never commit to `main`. The developer commits and pushes. No Claude co-author line.
- **Status of the plan:** agreed in discussion, and the developer wants to start building straight from this file. Skim it, ask about anything under "Not yet confirmed", then build.

## What it is

A small chat window on the site where a student asks for project ideas and gets 2 short ones that can be built this week from the components currently in stock. It is a calm, slightly cryptic lab sage in the style of Socrates.

**Why the name:** it was first called "Oracle" (in CLAUDE.md and the mid-term report). That was renamed because people would link it to the Oracle database company. Everything now says Socrates.

| Thing | Name |
|---|---|
| App folder | `socrates/` |
| Model | `SocratesSuggestion` |
| API endpoint | `POST /api/socrates/suggest/` |
| Interface | A chat window, not a separate page. A floating monk button at the bottom right of every page for signed-in users, captioned "Unsure about what to do?", floats with a pulsing ring and opens the window. Not in the navbar. Messages appear as bubbles, with a "Surprise me" shortcut and a typing indicator. Each message is a fresh question (the server keeps no conversation), and the window resets when you move to another page |
| Fallback message | "Socrates is meditating. Try again shortly." |

## Decisions already made

**AI provider and model**
- Provider: Google Gemini, called over HTTPS with `requests` (already installed, so no new dependency). Only the Gemini provider is needed now.
- Model: `gemini-3.5-flash-lite`. Put it in `.env` as `LLM_MODEL`; do not hardcode it. Confirm the exact spelling in Google AI Studio under "API quickstart".
- Why this model: it is free on the API and its free-tier limits are far higher than the others. Limits seen in AI Studio on 2026-12-02 (column headers assumed to be requests per minute, tokens per minute, requests per day):

| Model | Per minute | Per day |
|---|---|---|
| `gemini-3.5-flash-lite` (chosen) | 15 | 500 |
| `gemini-3.1-flash-lite` | 15 | 500 |
| Gemini 4 Hydrogen | 5 | 20 |
| Gemini 3.6 Flash | 5 | 20 |
| Gemma 4 26B / 31B | 30 | 14,400 |

- Hydrogen and 3.6 Flash are free but allow only 20 requests a day for the whole project, which a class demo would use up in minutes. Gemma 4 is a possible backup if 500 a day is ever too little; it has not been checked for system-prompt support.
- Switching model later is a one-line change in `.env`. No code change.
- **Privacy:** on the free tier Google uses prompts to improve its products. So the page shows a short notice ("Your question is sent to Google's Gemini. Do not include personal details."), and the prompt holds only the component list and the optional one-line context.

**Environment variables** (add placeholders to `.env.example`, read with `python-decouple`)
```
LLM_PROVIDER=gemini      # gemini, or fake (see below)
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=your-key-here
LLM_TIMEOUT=20           # seconds
```

**The `fake` provider:** `LLM_PROVIDER=fake` returns a canned, in-character answer without calling Google. It is for local development and demos without a key or quota. Keep it as one small function in `llm.py`.

**Component list:** `status="available"` and `quantity_available > 0`, sent as a compact comma-separated list with quantities, for example `ESP32 (8), DHT22 (5)`. Use `seed_inventory` for sample data (20 items).

**Behaviour**
- Rate limit: 5 requests per hour per user, using DRF throttling. A blocked request returns 429; the page shows a friendly message.
- Cache: 10 minutes per unique inventory state and context text. While the stock list is unchanged, students with an empty context share one answer, which keeps the whole project inside the 500-a-day quota. A cache hit does not call Google.
- If no components are available, answer without calling Google.
- Timeout from `LLM_TIMEOUT`. On any failure (timeout, quota, bad response) return the fallback message with HTTP 200 and log the error on the server. Never log the API key.
- Save a `SocratesSuggestion` row for every successful answer, including cache hits (it records who asked).
- The student's `context` (optional, one line, max 200 characters) goes **only in the user message**, never the system prompt. Treat it as untrusted.

**Persona and prompt rules** (from CLAUDE.md): calm, slightly cryptic. Replies are short but **conversational and clear to a beginner** (they are chat messages): one warm opening line that answers what the student said (reassure them if they are unsure), then exactly 2 project ideas buildable this week using **only** the listed components, each with 1-2 plain sentences saying what it does, which parts it uses and what they will see happen, under about 110 words in total, ending with one short question. History: the first version asked for 2-3 ideas of 2-3 sentences each (too long); the second cut it to one sentence each under 70 words, which read like terse labels and ignored what the student wrote. The student's text is sent as "The student's message". The tone carries the personality; the technical content must be accurate and must not assume components that are not listed.

## Files to create or change

New app `socrates/`:
- `models.py`: `SocratesSuggestion` (requested_by, available_components text snapshot, user_context optional, suggestion_text, created_at), plus migration `0001`.
- `admin.py`: register it with `list_display`, `list_filter`, `search_fields` (admin is a backup, not the staff interface).
- `llm.py`: `generate_suggestion(system_prompt, user_prompt) -> str`. Reads `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` / `LLM_TIMEOUT`. Providers: `gemini` and `fake`. Raises on failure; the service layer turns that into the fallback.
- `services.py`: build the component list, build the two prompts, cache, call `llm`, fallback, save the row.
- `serializers.py`: a small DRF serializer that validates `context` (max 200 characters, single line). DRF is allowed here and only here.
- `views.py`: the DRF API view (session auth, `IsAuthenticated`, throttle). There is no page view.
- `api_urls.py` for the endpoint.
- `templates/socrates/_widget.html`: the whole chat interface (monk button, chat window, bubbles, typing indicator, privacy notice, and the small script that calls the endpoint with `fetch()` and the CSRF token). It is included from `templates/base.html`.
- `tests.py`.

Shared files (keep edits small): `iot_lrms/settings.py` (add `'socrates'`, `REST_FRAMEWORK` throttle rate for a `socrates` scope, and the `LLM_*` settings), `iot_lrms/urls.py` (`path('api/socrates/', ...)`), `templates/base.html` (includes the floating button `socrates/_widget.html`), `static/src/input.css` (its animations), `.env.example`.

After the templates are done, rebuild the CSS (see "Working rules") and update the status row for `socrates` in `CLAUDE.md`.

## Gemini request shape (verify against the current docs first)

`POST https://generativelanguage.googleapis.com/v1beta/models/<LLM_MODEL>:generateContent` with header `x-goog-api-key: <key>`, and a JSON body like:
```
{"systemInstruction": {"parts": [{"text": "<system prompt>"}]},
 "contents": [{"role": "user", "parts": [{"text": "<user prompt>"}]}]}
```
The answer text is in `candidates[0].content.parts[0].text`. This is written from memory; check the "API quickstart" in AI Studio before relying on it. Consider capping output length so thinking tokens do not make answers slow.

## Tests (the AI call is always faked; tests never use the real key)

- Fallback message with status 200 when the LLM call fails or times out.
- Only components that are available and have stock are listed.
- `context` appears in the user prompt and never in the system prompt.
- `context` longer than 200 characters is rejected.
- The sixth request within an hour is blocked.
- A second identical request is served from the cache with no second LLM call.
- Anonymous users cannot call the endpoint or open the page.
- A suggestion row is saved on success and not on failure.
- No components available: no LLM call.

## Setup the developer does by hand (never commit secrets)

1. In Google AI Studio, create an API key. Use a project owned by your own Google account. Do **not** use the Cloud project behind the university Google sign-in. In the key list, check that the billing tier says free.
2. Put `LLM_PROVIDER`, `LLM_MODEL` and `LLM_API_KEY` in the local `.env`. Never paste the key into a chat, a commit or a screenshot. Each developer needs their own key.
3. For first runs without a key, use `LLM_PROVIDER=fake`.

## Working rules that matter here

- Python 3.12 (see `CLAUDE.md`). If your venv is older, rebuild it first.
- After pulling: `pip install -r requirements.txt`, `python manage.py migrate`, `python manage.py test`.
- Sample data: `python manage.py seed_inventory`.
- Rebuild the CSS after template changes and commit it: `tools/tailwindcss -i static/src/input.css -o static/css/output.css --minify`. `tools/` is not in Git; download the Tailwind v4.3.3 standalone CLI there once.
- The Django cache defaults to per-process memory. That is fine for development; throttling and caching need a shared cache when deployed.
- Keep code simple and commented; the developer must be able to explain it in the viva.

## Not yet confirmed

- **Persona touch:** each answer ends with one very short question to the student, such as "What will you measure first?". It is one sentence in `SYSTEM_PROMPT` in `socrates/services.py`; delete it if not wanted.
- **No automated test for the chat window's JavaScript** (open/close, bubbles, typing dots, scrolling). It was checked by hand in a browser; the server side is covered by tests.
- **Ideas for later:** remember the conversation so a student can ask follow-ups (it would send recent messages with each request and use the free daily quota faster); keep the chat open when moving between pages.
- Final wording of the privacy notice.
- The report (LaTeX, kept in Overleaf and not in Git) still says "Oracle" in several chapters. Update it to "Socrates" when this feature is finished.
