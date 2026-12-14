# 5. Own session table first, sign-in providers plugged in later

Status: accepted, 2026-12-03

Sessions are random tokens in a signed cookie; the database keeps only their SHA-256, with rotation
and logout. Google, GitHub and email with password plug into it, each switched on by its own keys.
Development builds can also sign in by name at `/dev/login`, which is never mounted in production.

Why: the guard, isolation tests and every screen could be built before OAuth credentials existed.
Cost: production has no way in until the keys of at least one provider are set.
