# 3. Photos behind an `ImageStore` port, in Postgres until a Blob token is set

Status: accepted, 2026-12-05

Photos are re-encoded to WebP (800 px, 120 KB at most), encrypted, and stored through `ImageStore`.
With `BLOB_READ_WRITE_TOKEN` set, the private Vercel Blob adapter takes over at 1280 px and 400 KB; both
adapters pass the same contract tests. Photos already in Postgres are not moved.

Why: no extra provider before it is needed, and the free Neon plan holds a 400 MB photo ceiling
(40% of 1 GB) with uploads pausing at 80% of it. Cost: photos share the database's storage budget.
