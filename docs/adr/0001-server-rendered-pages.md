# 1. Server-rendered pages, small ES modules, no build step

Status: accepted, 2026-12-01

FastAPI renders every screen with Jinja templates; forms work without JavaScript. Browser code is a
handful of ES modules served as they are from `memory_bank/static` and tested with `node --test`.

Why: one runtime to deploy on Vercel, a strict nonce CSP with no inline script, and nothing to bundle.
Cost: no client-side routing; each module is wired by hand on the page that needs it.
