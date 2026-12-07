# 4. One daily cron job made of locked, retryable steps

Status: accepted, 2026-12-03

Vercel Hobby runs a cron once a day, so `/cron/daily` (bearer `CRON_SECRET`) does everything: reminders
first, then retention, photo cleanup and sweeps. Each step takes a per-day lock in `job_runs`, so a
retried call skips finished steps and reruns failed ones.

Why: fits the free plan without a queue. Cost: everyone gets the reminder at the same time (07:00 UTC, 08:00 in Lagos).
