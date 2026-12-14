# Roadmap

Full plan: slices S1 to S33 plus S31a to S31c (see the project spec). SZ is the final review.

## Done

- [x] S0 baseline and S1 scaffold: FastAPI app, pinned deps, pytest, ruff, mypy, licence, SECURITY.md, CI (lint, types, tests, import check, pip-audit)
- [x] S2 typed settings, JSON logs with request id and secret scrubbing, one error shape, `/healthz`
- [x] S3 database layer: models, Alembic migration 1, `UserScopedRepository`, `/readyz`
- [x] S5 crypto: HKDF per-user keys, `version | key_id | nonce | ciphertext` envelope, AES-GCM
- [x] S6 seed bank: 120 questions, 40 per tone, validated loader
- [x] S7 safety checker: blocklist by category, length, markup and link rules
- [x] S8 daily picker: seeded per user and day, tone dial, no tone three days running
- [x] S9 security: headers and nonce CSP, signed double-submit CSRF, SQL-backed rate limiter
- [x] S4 `Clock` port (system clock in the app, fake in tests), landed with the rate limiter
- [x] Sessions (signed cookie, hashed row id, rotation, logout), dev-only login stub, route protection test
- [x] S12 guard: `current_user`, browsers without a session go to the landing page, API callers get 401
- [x] S13 Today page: sealed card, skip, report (a reported question never returns for that user); seed bank synced by `tasks.py migrate`
- [x] S14 text answers: AES-GCM per user, idempotency key (migration 2), one a day, kept 366 days, rate limited
- [x] S15 answer page: textarea, save, "Kept until" on Today
- [x] S31c dev-only gallery of all 15 mascots at `/dev/mascots` (not mounted in production)
- [x] Menu screen with the day's mascot; every page header links to it
- [x] S31a and S31b: 15 mascots and copy shipped as is, typed loader, `mascot_for`, landing and Today wired, `?mascot=` in dev only
- [x] S21 archive: months newest first, skipped days dashed, "kept N more days"
- [x] S22 archive search over the user's own decrypted text and questions
- [x] S23 "a year ago today" card and entry detail; another user's entry is a plain 404
- [x] S24 settings: tone dial as radio pills, gentle shortcut on Today, sign out, public privacy page
- [x] S25 export (zip of JSON, rate limited, no-store) and account deletion in one transaction, typed confirmation
- [x] S26 retention: answers deleted at 366 days, old days and rate-limit windows swept
- [x] S29 daily cron: `CRON_SECRET` bearer, per-step `job_runs` lock, failed steps retried, `vercel.json`
- [x] S16 server-side photo pipeline: decode check, pixel bomb guard, upright, no metadata, WebP under 400 KB
- [x] S18 storage ledger: per-user quota (8 MB), global ceiling (400 MB, 40% of Neon's 1 GB), uploads pause at 80%, Settings meter
- [x] S19 `ImageStore` port, Postgres adapter (migration 3), contract tests; photo answers (text, photo or both)
- [x] S20 photos served only to their owner, `Cache-Control: private`; entry page shows the photo
- [x] S15 rest: character counter and the draft kept on this phone (`static/draft.mjs`)
- [x] S17 client compressor (`static/compress.mjs`, Node tests) with the before and after size
- [x] S25 rest: photos in the export; S26/S29 rest: expired photos purged and released, storage warning step
- [x] An answer names its assignment, so one sent after midnight is refused instead of landing on the next question
- [x] S30 offline queue: the page saves through `/api/answers`; with no signal the answer waits in IndexedDB (`static/outbox.mjs`), Today sends it, refused ones can be copied, then let go

## To do

- [x] S10 GitHub sign-in: `GitHubProvider` on the same port, PKCE, no scope, account keyed by the numeric GitHub id; switches on with `GITHUB_CLIENT_ID`/`SECRET` (live check waits on the OAuth apps)
- [x] Email sign-up: Argon2id hashes, `EmailSender` port and Resend adapter, a one-hour link that joins the account holding that verified email (migration 6); switches on with `RESEND_API_KEY`, `EMAIL_FROM` and `PUBLIC_URL`
- [x] Email sign-in on the landing page: the decoy hash keeps misses as slow as hits, ten guesses an hour per address, old hashes upgraded on sign-in
- [x] Password reset by emailed link: the same answer and a mail either way, a new password signs out every other session
- [x] One account per verified email across Google and GitHub: `identities` table (migration 5), HMAC email index, verified emails only (Google `email_verified`, GitHub verified primary); password accounts join once their sign-up link is clicked
- [x] S11 Google sign-in: `OAuthProvider` port, Authlib code flow with PKCE, ten-minute state cookie, rate-limited callback, account found or opened by Google id
- [x] S19 rest: Vercel Blob private-store adapter (HTTP API v13, 10 s timeout, owner-prefixed pathnames), full-size plan, a store outage is 503 and never a lost answer; live check waits on `BLOB_READ_WRITE_TOKEN`
- [x] Image trash (migration 4): account deletion and a save that loses a race queue their photos; the daily job deletes 50 a run and keeps any the store refuses (S25)
- [x] A deleted account gives its photo bytes back to the global budget
- [x] S24 rest: reminders switch on Settings (with S28)
- [x] S27 LLM question top-up: `QuestionGenerator` port, chat-completions adapter (20 s read timeout, one retry), daily refill of up to 3 checked questions per tone until each has 150
- [x] S28 part one: VAPID key script, subscriptions (push services only, keys sealed), Settings switch with the iPhone note and blocked state, `/sw.js`
- [x] S28 rest: `PushSender` port, pywebpush adapter (10 s timeout), reminder step first in the daily job: one retry, three failures in a row hold the rest, gone subscriptions forgotten
- [ ] S30 rest: PWA manifest (needs the home-screen icon decision)
- [x] S31 design pass: self-hosted fonts, stamp reveal with focus, one glitching word on unsettling questions, press and busy states, broken-mascot fallback, session-expired notice, landing encryption line
- [x] S31 rest: every screen and the 15 mascots checked at 360px in a browser: no overflow, one broken title fixed
- [x] Streak pill on Today (days answered in a row; a skip or a missed day resets it) opening `/streak`: current, longest, days missed over the past year, a 12-week map; Menu links to it
- [x] S32 README deploy notes, five ADRs (`docs/adr`), Vercel entrypoint in `pyproject.toml`, Python pinned; CI and `pip-audit` were already in
- [x] Production start: form parser and `requests` pinned (a clean install could not import the app), statement timeout set per transaction (Neon's pooled address refuses it at startup), startup errors quote no values
- [x] The whole suite also runs on a real Postgres (`TEST_DATABASE_URL`), locally and in CI; migrations 4 to 6 rehearsed there with rows in place
- [x] S29 fix: two cron triggers at once no longer run the same step twice (no double reminders); each step holds its `job_runs` row
- [x] Replies wait for the commit (a failed one used to be announced as saved); a database that does not answer is a 503; reports are rate limited
- [x] S24 rest: an old photo can be deleted from its day in the archive, its space comes back, the words and the day stay
- [x] S17 rest: the answer page shows the chosen photo with a Remove button; a slow first photo no longer replaces the second
- [x] S31 rest: photo space bar on the answer page and in Settings; the year-ago card offers the export before the answer expires
- [ ] SZ final review and fixes (S33)

## Next up

First: bring the live site up. It still stops at startup; with the local values the cause is the missing `VAPID_SUBJECT`.

Email and password sign-in is built and waits on `RESEND_API_KEY`, `EMAIL_FROM` and `PUBLIC_URL`; run
`tasks.py migrate` (migration 6) when they go in. The dev sign-in goes when the first real one is live.
Then the S30 manifest (needs the home-screen icon) and SZ (final review).
Waiting on: `BLOB_READ_WRITE_TOKEN` for a live Blob check, `tasks.py migrate` on Neon (migrations 4 to 6),
the OAuth apps and the Resend domain for live sign-in checks.
