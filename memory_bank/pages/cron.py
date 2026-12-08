"""The single daily cron endpoint. Vercel calls it with `Authorization: Bearer <CRON_SECRET>`."""

import hmac
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Request

from memory_bank.jobs import daily_steps, run_daily

router = APIRouter()


@router.get("/cron/daily")
def daily(request: Request) -> dict[str, list[dict[str, str]]]:
    secret: bytes | None = request.app.state.cron_secret
    sent = request.headers.get("authorization", "").encode()
    if secret is None or not hmac.compare_digest(sent, b"Bearer " + secret):
        raise HTTPException(401)
    state = request.app.state
    steps = daily_steps(
        state.image_store,
        state.storage_plan,
        state.cipher,
        state.push_sender,
        state.question_generator,
    )
    return {"steps": [asdict(r) for r in run_daily(state.db_sessions, state.clock.now(), steps)]}
