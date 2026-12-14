# Cherish it, while you can

One question a day (sincere, funny or quietly unsettling). Answer with words or
a photo; it is kept, private, for a year. Repo name: `memory-bank`.

Design decisions live in [docs/adr](docs/adr); the plan is in [ROADMAP.md](ROADMAP.md).

## Run locally

Python 3.12+.

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python tasks.py check
.venv\Scripts\python tasks.py migrate   # schema plus seed questions; SQLite locally, Postgres via DATABASE_URL
.venv\Scripts\python tasks.py dev
```

Tests use SQLite, or a local throwaway Postgres named in `TEST_DATABASE_URL` (wiped before every test). CI runs both.

Without any sign-in keys, development builds still let you in with any lowercase name via
`POST /dev/login` (never mounted in production).

A daily Vercel cron (`vercel.json`, 07:00 UTC) calls `/cron/daily` with `CRON_SECRET` to send the
reminders (one time for everyone: Hobby cron runs once a day, so there are no per-user times), delete
expired answers (photos first, giving their space back) and old rate-limit windows, and to log a
warning once photo uploads have paused. Each step runs at most once a day.

Photo storage budget (`memory_bank/images/storage.py`): 8 MB per user, and uploads pause for
everyone at 80% of a 400 MB ceiling, 40% of Neon's free 1 GB. Settings shows each user's usage.
A photo can be deleted early from its day in the archive, which gives its space back.
An answer can carry one photo: re-encoded to WebP (800 px, 120 KB at most), encrypted, kept in Postgres.
With `BLOB_READ_WRITE_TOKEN` (a private Vercel Blob store) photos go there instead: 1280 px, 400 KB at most,
25 MB per user, uploads paused at 80% of Hobby's 1 GB. Photos already in Postgres are not moved.
A deleted account's photos are queued in `image_trash` and the daily job deletes them (50 a run, retried).
The answer page shrinks a photo in the browser first (`static/compress.mjs`, tests run with `python tasks.py jstest`, Node 18+).

Reminders use web push. `python tasks.py vapid` prints a fresh VAPID key pair as env lines; without
them (and `VAPID_SUBJECT`) Settings says reminders are off. Each browser opts in from Settings (worker at `/sw.js`).

With the `LLM_*` values (as in excuse-generator) the daily job adds up to 9 checked questions a day
until each tone has 150; without them the seed bank carries on alone.

## Deploy

Vercel Hobby, Python 3.12 (`.python-version`); Vercel finds the app through `[tool.vercel]` in `pyproject.toml`.

1. Import the repo in Vercel, then add Neon from the Vercel Marketplace (it sets `DATABASE_URL`).
2. Google sign-in: a Cloud Console OAuth web client with the redirect URI
   `https://<site>/auth/google/callback`; set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
   GitHub sign-in: an OAuth app per site with the callback `https://<site>/auth/github/callback`;
   set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. Google and GitHub sign-ins with the same
   verified email share one account (the email itself is never stored, only an HMAC of it).
   Email and password: a Resend key and a sender on a domain verified there; set `RESEND_API_KEY`,
   `EMAIL_FROM` and `PUBLIC_URL` (the site's own https address, used in the emailed links).
3. Set `ENVIRONMENT=production`, `SESSION_SECRET`, `ENCRYPTION_MASTER_KEY`, `CRON_SECRET`, and the
   three `VAPID_*` values for reminders (`.env.example` says how to make each).
4. Run `python tasks.py migrate` once with the production `DATABASE_URL`, and again after a release
   that adds a migration.
