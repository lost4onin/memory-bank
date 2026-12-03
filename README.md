# Cherish it, while you can

One question a day (sincere, funny or quietly unsettling). Answer with words or
a photo; it is kept, private, for a year. Repo name: `memory-bank`.

## Run locally

Python 3.12+.

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python tasks.py check
.venv\Scripts\python tasks.py migrate   # schema plus seed questions; SQLite locally, Postgres via DATABASE_URL
.venv\Scripts\python tasks.py dev
```

Until GitHub sign-in exists, development builds sign in with any lowercase name via
`POST /dev/login` (never mounted in production).

A daily Vercel cron (`vercel.json`, 07:00 UTC) calls `/cron/daily` with `CRON_SECRET` to delete
expired answers and old rate-limit windows. Each step runs at most once a day.
