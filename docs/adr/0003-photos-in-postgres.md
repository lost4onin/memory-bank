# 3. Photos behind an `ImageStore` port, kept in Postgres for now

Status: accepted, 2026-12-05

Photos are re-encoded to WebP (800 px, 120 KB at most), encrypted, and stored through `ImageStore`.
The Postgres adapter is the only one today; a private Vercel Blob adapter joins the same contract tests
once a Blob token exists.

Why: no extra provider before it is needed, and the free Neon plan holds a 400 MB photo ceiling
(40% of 1 GB) with uploads pausing at 80% of it. Cost: photos share the database's storage budget.
