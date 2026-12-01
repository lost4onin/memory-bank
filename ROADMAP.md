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

## To do

- [ ] S4 `Clock` and fake clock
- [ ] S9 security layer: headers and nonce CSP, CSRF, Postgres-backed rate limiter
- [ ] S10 GitHub OAuth login, sessions, logout (needs OAuth app)
- [ ] S11 Google OAuth (needs OAuth client)
- [ ] S12 auth guard and route protection test
- [ ] S13 to S15 Today page, text answers, answer page
- [ ] S16 to S20 image pipeline, compressor, storage accounting, `ImageStore`, image serving (S19 needs storage choice)
- [ ] S21 to S23 archive, search, "a year ago today"
- [ ] S24 to S26 settings, export and deletion, retention job
- [ ] S27 LLM question top-up (needs LLM key)
- [ ] S28 to S30 web push, daily cron, PWA and offline queue
- [ ] S31, S31a to S31c design pass and mascots
- [ ] S32 docs, ADRs, deploy notes
- [ ] SZ final review and fixes (S33)

## Next up

S9 security layer (S4 `Clock` lands with its first user, the rate limiter in S9).
