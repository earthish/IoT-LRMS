# IoT Lab Resource Management System (IoT-LRMS)

Web app for the IoT lab at XIM University. Students log in with their university Google account, browse lab instruments, request to issue them (needs approval), and book time slots for shared resources such as the 3D printer. Lab staff and faculty approve requests and manage inventory. A "Socrates" feature (a calm lab sage) suggests project ideas based on the components currently available.

This is a university deliverable built by a team. Each developer must be able to explain every part of the code. Prefer clear, simple code over clever code, and add short comments where the logic is not obvious (especially auth and booking conflicts).

## Stack

- Backend: Django
- Database: PostgreSQL, also for local development (the booking overlap rule only exists in PostgreSQL)
- Auth: `django-allauth` with the Google provider
- Frontend: **Django templates + Tailwind**, server-rendered. Views query the database directly and render HTML — there is no separate frontend project and no API layer for the core flow (auth, inventory, issue requests, bookings). Every role does its daily work on the site's own styled pages (see "Staff pages"). Django admin is only a backup for the superuser and the place to change user roles.
- Django REST Framework is installed but used **only** for isolated features that need async JSON calls from a template via `fetch()` — currently just the Socrates endpoint (see below). Do not build DRF serializers/viewsets for inventory, issue requests, bookings, or users. Those are plain Django views returning rendered templates.
- QR codes: `qrcode` (Python)
- Config: environment variables via `python-decouple` or `django-environ`
- Socrates LLM: a fast, lightweight model behind a small provider wrapper (see below)

### Why templates, not an API-consuming frontend
This project has no separate client app (no mobile app, no SPA) right now. A full API layer (serializers, viewsets, a separate frontend fetching and re-rendering JSON) adds a layer of indirection with no payoff here, and is harder for a teammate with no frontend-framework experience to work on. Django's own request → view → template → response cycle is simpler to build, debug, and explain. If an Android app or SPA is ever built later, the DRF layer can be added incrementally app-by-app at that point — it does not need to be designed in now.

## Project layout

```
iot_lrms/               # project settings
users/                  # custom user model, roles, Google auth hooks
inventory/              # Instrument model, categories, QR generation
issue_requests/         # IssueRequest workflow (request -> approve -> return)
bookings/               # Slot booking for shared resources, conflict prevention
notifications/          # email (and optional in-app) alerts
socrates/               # LLM-powered project idea suggestions
dashboard/              # utilization and admin analytics
```

## Features and status

The whole project is to be built, not only what was shown at mid-semester. Features can be built in any order and in parallel, as long as what a feature needs is already merged into `main`. Update this table in the same branch as the feature.

| Feature | Status | Needs first | Owner |
|---|---|---|---|
| `users` | Done | - | - |
| `inventory` | Done, except datasheet and QR code. Photos: an optional `image` file field (plain `FileField` with a type and size check, so no Pillow), stored in `media/` (not in Git). `seed_inventory` attaches the sample photos from `inventory/seed_images/` to instruments without one; run it again after pulling to get them | - | to be decided |
| `issue_requests` | Workflow done, including students cancelling a pending or approved request. Not built: partial issue/return (details to be decided) | - | to be decided |
| Staff pages | Done, except datasheet on the instrument form. Faculty can upload or remove a photo there. Request list and request page, maintenance page, add/edit and delete/retire instruments | `inventory`, `issue_requests` (both merged) | anjalii1312 |
| Move to PostgreSQL | Done. Every developer runs a local PostgreSQL database (see Team workflow) | - | Prithvish |
| `bookings` | Done. Daytime and overnight slots, approved by staff on `/bookings/manage/`. "Completed" and "no show" are set in Django admin | PostgreSQL | Prithvish |
| `notifications` | Not started | `issue_requests` (merged) | to be decided |
| `socrates` | Done. A floating sage button opens a chat window on every page for signed-in users. Real answers from Gemini (`gemini-3.5-flash-lite`), or sample answers with `LLM_PROVIDER=fake` (the default, no key needed). Each message is a fresh question; it does not remember the conversation. Details: `docs/socrates-plan.md` | `inventory` (merged) | Prithvish |
| `dashboard` | First version done. Booking statistics not built | `bookings` for booking statistics | to be decided |
| Deployment | Not started | the features above | to be decided |

Work on one feature at a time and stop when it is complete, so the developer can review the diff, run it, and commit.

## Team workflow

- One branch per feature, created from an up-to-date `main`. Changes reach `main` only through a GitHub pull request.
- Never commit to, merge into, or force-push `main`. Developers commit and push themselves unless they ask Claude to.
- Do not add a Claude co-author line or any other Claude attribution to commits or pull requests.
- Never commit `.env`, `db.sqlite3`, `venv/`, `tools/`, `design/` or `report/`.
- Check who owns a feature before starting it. Do not change another person's feature without telling them.
- Keep edits to shared files small: `iot_lrms/settings.py`, `iot_lrms/urls.py`, `templates/partials/navbar.html`, `requirements.txt` and this file.
- After pulling `main`: `pip install -r requirements.txt`, `python manage.py migrate`, `python manage.py test`.
- PostgreSQL setup, once per machine: install PostgreSQL, run `createdb iot_lrms`, copy the `DB_*` lines from `.env.example` into `.env` with your PostgreSQL user, then `python manage.py migrate` and `python manage.py seed_inventory`. SQLite data does not carry over: sign in again and set roles in the admin.
- If two branches add a migration to the same app, merge `main` into the feature branch and create a merge migration (`python manage.py makemigrations --merge`).

## Styling (Tailwind)

- `static/css/output.css` is built from the templates and is committed. A new Tailwind class has no effect until it is rebuilt.
- After changing any template, rebuild and commit the file with the change: `tools/tailwindcss -i static/src/input.css -o static/css/output.css --minify` (use `--watch` instead of `--minify` while working).
- `tools/` is not in Git. Each developer downloads the Tailwind v4.3.3 standalone CLI into it once.
- If `output.css` has a merge conflict, rebuild it instead of editing it by hand.
- Reuse `templates/base.html` and the colours and styles of the existing pages.

## Authentication rules (security critical)

- Only accounts with an email on exactly `xim.edu.in` (employees) or `stu.xim.edu.in` (students) may sign in. Everyone else is rejected, including lookalikes such as `notxim.edu.in`, `xim.edu.in.evil.com` and other subdomains.
- Enforce this **server-side**. Passing the `hd` hosted-domain parameter to Google is only a UX hint and can be bypassed, so it is not sufficient on its own. Implement a custom allauth adapter (`DefaultSocialAccountAdapter` / `DefaultAccountAdapter`) that checks the email domain and that the email is verified, and rejects sign-in and sign-up otherwise.
- Disable local username/password signup. Google is the only login method. A superuser created with `createsuperuser` is fine for initial admin access.
- Never trust role or domain information sent from the frontend. Derive it from the authenticated user on the server.
- Google client ID/secret, Django `SECRET_KEY`, DB credentials, and LLM API keys come from environment variables. Never commit them. Provide a `.env.example` with placeholder values and keep `.env` in `.gitignore`.

## Roles and permissions

Use a custom user model from the very first migration (`AUTH_USER_MODEL = "users.User"`), with a `role` field:

- `student`: browse instruments, create issue requests, book slots, view own history
- `lab_assistant`: browse instruments, approve/reject requests, mark instruments returned or under maintenance, and view the dashboard
- `faculty`: everything a lab assistant can do, plus manage inventory (add, edit, delete/retire, restore) and export reports (export is planned later)

Only students borrow items: lab assistants and faculty (including superusers with the faculty role) have no request basket or "My requests" page. Use `can_request()` in `users/permissions.py`. Everyone signed in can book time slots: a student's booking waits for staff approval, a staff booking is approved at once.

Enforce permissions in the Django views themselves, using the checks in `users/permissions.py` at the top of each view — not only by hiding buttons in the template. New users default to `student`. Only a superuser or faculty can change roles (via Django admin).

## Data model

```
User
  email (unique), name, role, department, roll_number (nullable)

Instrument
  name, category, description, image, datasheet (optional file),
  status: available | in_use | maintenance | reserved
  is_bookable (bool)   # true for shared resources like the 3D printer -> use bookings
  is_retired (bool)    # "deleted" but kept because it has history; hidden everywhere
  quantity_total, quantity_available   # for components with multiple units
  qr_code (generated)

IssueRequest            # one request = a basket of one or more instruments
  user -> User, purpose, course_or_project (optional),
  duration_days (set by the student, max 30; due_at = issued_at + duration_days),
  status: pending | approved | rejected | issued | returned | cancelled
  requested_at, reviewed_by -> User (nullable), reviewed_at,
  rejection_reason (shown to the student),
  issued_at, due_at, returned_at,
  condition_on_issue, condition_on_return

IssueRequestItem        # one line per instrument in the request
  request -> IssueRequest, instrument -> Instrument, quantity (>= 1)

Booking
  resource -> Instrument (is_bookable=True), user -> User,
  kind: daytime | overnight, purpose,
  start_time, end_time,
  status: pending | confirmed | rejected | cancelled | completed | no_show   # confirmed is shown as "Approved"
  reviewed_by -> User (nullable), reviewed_at,
  staff_note (why staff rejected or cancelled it, shown to the booker)

UsageLog
  user, instrument, action (requested | approved | rejected | issued | returned | booked | cancelled), timestamp, note

SocratesSuggestion
  requested_by -> User, available_components (text snapshot), user_context (optional),
  suggestion_text, created_at
```

## Key logic requirements

**Booking conflict prevention.** Two bookings for the same resource must never overlap. Enforce this at the database level, not just in Python, to avoid race conditions when two students book at once. Use PostgreSQL with `django.contrib.postgres.constraints.ExclusionConstraint` on the resource and the time range (`RangeOperators.OVERLAPS`, ignoring cancelled bookings). Also validate in the Django form so users get a clear error message. Enforce `end_time > start_time` and no bookings in the past.

**Booking rules** (in `bookings/services.py`):
- Lab hours are 9:30 to 17:00, Monday to Friday. Times go in 30-minute steps, up to 14 days ahead.
- Daytime: inside lab hours, at most 4 hours. Overnight: always 17:00 to 9:30 on the next working day (Friday night runs to Monday). One upcoming overnight booking per person.
- A student's booking is a request (`pending`). Several students may ask for the same time; pending requests do not hold the slot. Lab assistants or faculty approve or reject (rejecting needs a reason). Approving rejects the other pending requests that overlap it. Staff bookings are approved at once. Only approved (and completed / no-show) bookings hold the slot, so only they are covered by the database constraint.
- The booker or staff can cancel before the slot starts. Maintenance or removing the resource cancels the bookings that have not started.
- `completed` / `no_show` are set by staff in Django admin for now.
- Every booking change writes a `UsageLog` entry (booked, approved, rejected, cancelled).

**Issue request workflow.**
1. Student adds available instruments to a basket (kept in the session), then submits it as one request (`pending`). A submitted request cannot be edited; forgotten items go in a new request. A student may have only one open (pending or approved) request per instrument.
2. Lab assistant or faculty approves or rejects the whole request (record who and when). Rejecting on the site needs a reason, which the student sees. Approving does not reserve stock.
3. On issue, decrement availability for every item, set `due_at`, record condition notes. All or nothing: if any item has too few units left, nothing changes.
4. On return, increment availability, record return condition.
   The student can cancel their own request while it is pending or approved (nothing handed over, so stock does not change). Issued requests cannot be cancelled. Cancelled requests appear under their own filter on the staff request list.
5. Every transition writes a `UsageLog` entry per item and triggers a notification (notifications are wired in when the `notifications` app is built).
6. Wrap state changes that touch quantity in `transaction.atomic()` with `select_for_update()` so two approvals cannot over-issue the same item.

**Maintenance.** Putting an instrument under maintenance (maintenance page, edit form or admin) covers all its units and rejects every pending or approved request that includes it, as a whole request, with the reason shown to the student. Issued items are not affected. It cannot be issued while under maintenance.

**Removing instruments.** Faculty delete from the site. An instrument with no request or usage history is deleted for good; one with history is retired (`is_retired`) and can be restored. Removal is refused while units are issued, and waiting requests are rejected. Every new list or query of instruments must skip retired ones.

**Notifications.** Send an email on request approved, request rejected, and an upcoming due date. Keep the sending logic in `notifications/` so it can be swapped out later. To be decided when planning: how early the due-date reminder is sent and which email service is used.

**Low stock.** An instrument is low on stock when 3 or fewer units are left, or 20% or less of the total. The rule lives in `inventory/services.py`; every page must reuse it, not define its own.

## Staff pages

Staff and faculty work on the site's own pages, not in Django admin.

- Lab assistant and faculty: a request list filtered by status, and a request page to approve, reject with a reason, issue with condition notes, and mark returned. They can also mark an instrument as under maintenance (`/inventory/maintenance/`).
- Lab assistant and faculty: booking requests at `/bookings/manage/`, shown as the "3D printer bookings" tab of Manage requests (approve, reject with a reason, cancel upcoming bookings). The tab switch is the `manage_switch` tag in `bookings/templatetags/booking_tags.py`.
- Faculty only: add, edit, delete/retire and restore instruments, including the photo. Datasheet is not built yet. Categories are still added in the admin.
- Role decorators are in `users/permissions.py`: `staff_required`, `faculty_required`, `student_required`.
- Reuse the functions in each app's `services.py`; do not repeat workflow logic in views.
- Check the role in every view using `users/permissions.py`. Actions that change data use POST with CSRF protection.
- Dashboard links point to these pages, not to Django admin.

## Socrates feature

A "monk/Socrates" style persona that suggests what can be built with the components currently available.

- This is the one place DRF is used. Endpoint: `POST /api/socrates/suggest/` (authenticated, session-based). Optional body field `context` (one line from the student, max 200 characters). Called from a template via `fetch()` so the suggestion can appear without a full page reload.
- Query instruments with `status="available"` (and `quantity_available > 0`, not retired), build a compact comma-separated list, and send it to the LLM.
- Put the LLM call in `socrates/llm.py` behind a single function, e.g. `generate_suggestion(system_prompt, user_prompt) -> str`. Read the provider, model name, and API key from environment variables so the provider can be changed without touching the views.
- System prompt: a calm, slightly cryptic lab monk. The reply is one friendly chat message for a beginner: a warm opening line that answers what the student said, then 2 project ideas buildable this week using only the listed components (1-2 plain sentences each: what it does, which parts, what they will see), under about 110 words in total, ending with one short question. The tone carries the personality; the technical content must stay accurate and must not assume components that are not in the list.
- Treat the student's `context` text as untrusted input. Keep it in the user message only, never in the system prompt.
- Rate-limit per user (for example 5 requests per hour) using DRF throttling, and cache results briefly per unique inventory state.
- Set a request timeout. On any failure, return a friendly fallback message ("Socrates is meditating. Try again shortly.") with a 200 status and log the error server-side.
- Save each suggestion to `SocratesSuggestion`.
- The interface is a chat window, not a separate page. A floating monk button at the bottom right of every page for signed-in users ("Unsure about what to do?") opens it, and each message calls the endpoint. It is not in the navbar. Each message is a fresh question; the server does not keep a conversation.
- Provider: Google Gemini through its HTTPS API using `requests` (no new dependency). Model: `gemini-3.5-flash-lite`, set in `.env`. Free-tier prompts are used by Google to improve its products, so the page warns students not to type personal details, and the prompt contains only the component list and the optional one-line context.
- Full plan, decisions and test list: `docs/socrates-plan.md`.

## API conventions (Socrates only)

- Lives under `/api/socrates/`, JSON only, session auth via allauth. No other app should add `/api/` endpoints unless a real second client (mobile app, SPA) is actually being built.
- Everywhere else: plain Django views, `select_related` / `prefetch_related` on queries that list or join, and Django's built-in `Paginator` for long lists rendered in templates.

## Code conventions

- Python 3.12 for everyone: build the venv with 3.12 (Django 4.2 supports up to 3.12, so do not use 3.13 or newer). Follow PEP 8, format with `black`, sort imports with `isort`.
- Small focused functions; put business logic (approval, booking, availability) in a `services.py` per app rather than inside views.
- Every app gets tests in `tests.py` or `tests/`. At minimum cover: non-`xim.edu.in` login rejected, role permissions, overlapping booking rejected, approval/return updates availability correctly, Socrates fallback on LLM failure.
- Migrations are committed. Never edit an applied migration; add a new one.
- Register all models in Django admin with useful `list_display`, `list_filter`, and `search_fields`. Admin is a backup, not the staff interface.

## Model to use in Claude Code

Default to Sonnet for implementation work (apps, serializers, views, migrations, tests) — it's faster, cheaper, and handles well-defined Django work fine. Switch to Opus only for: the Google auth adapter (security-sensitive, worth the extra scrutiny), the booking overlap/race-condition logic in `bookings`, and any case where Sonnet's output is wrong after a couple of attempts. Switch back to Sonnet afterward.

## How to work with me

"Me" is whichever team member is running Claude.

- Before writing code for a new feature, show a short plan and wait for approval.
- Make small, reviewable changes. After each feature, list the files changed, how to run it, and how to test it.
- Ask when a requirement is ambiguous instead of guessing.
- Do not add features, dependencies, or refactors that were not requested.
- If something in this file conflicts with what would be simpler or safer, say so and explain why before deviating.

## Out of scope for now

Mobile app, real-time WebSockets, penalty/priority scoring, consumables stock alerts, and PDF/Excel export are planned later. Do not build them unless asked.
