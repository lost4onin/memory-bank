"""Reminder subscriptions from the Settings page, and the service worker that shows them."""

from datetime import timedelta
from importlib.resources import files

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.responses import Response

from memory_bank.pages.deps import CurrentUser, Db, Now
from memory_bank.push.subscriptions import Endpoint, Reminders, Subscription
from memory_bank.security.ratelimit import Limit, limit_by_address

router = APIRouter()
SUBSCRIBES = Limit("push", max_hits=10, window=timedelta(hours=1))
_WORKER = files("memory_bank").joinpath("static", "sw.js")


@router.get("/sw.js", include_in_schema=False)
def service_worker() -> Response:
    """Served from the root so its scope is the whole app; never cached, so updates land."""
    return FileResponse(
        str(_WORKER), media_type="text/javascript", headers={"cache-control": "no-cache"}
    )


@router.post("/api/push/subscription", dependencies=[Depends(limit_by_address(SUBSCRIBES))])
def subscribe(
    request: Request, user: CurrentUser, db: Db, now: Now, subscription: Subscription
) -> Response:
    if request.app.state.vapid_public_key is None:
        raise HTTPException(503)
    Reminders(db, user, request.app.state.cipher).subscribe(subscription, now)
    return Response(status_code=204)


@router.delete("/api/push/subscription", dependencies=[Depends(limit_by_address(SUBSCRIBES))])
def unsubscribe(request: Request, user: CurrentUser, db: Db, body: Endpoint) -> Response:
    Reminders(db, user, request.app.state.cipher).unsubscribe(body.endpoint)
    return Response(status_code=204)
