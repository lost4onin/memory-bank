"""Photos to remove from the image store once the database no longer points at them.

Queued in the same transaction that lets go of them (an account deletion, a save that lost a
race), so none is forgotten; the daily job deletes them and keeps any the store refuses."""

import uuid
from collections.abc import Callable, Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.db.models import TrashedImage
from memory_bank.images.store import ImageStore, StoreUnavailable

# Each delete is one request with a 10 s timeout; 50 keep a run well inside a function's limit.
BATCH = 50


def throw_away(db: Session, owner_id: uuid.UUID, refs: Iterable[str], now: datetime) -> None:
    db.add_all(TrashedImage(owner_id=owner_id, ref=ref, queued_at=now) for ref in refs)


def empty_trash(image_store: Callable[[Session], ImageStore]) -> Callable[[Session, datetime], str]:
    def step(db: Session, now: datetime) -> str:
        store = image_store(db)
        queued = db.scalars(select(TrashedImage).order_by(TrashedImage.id).limit(BATCH)).all()
        held = 0
        for item in queued:
            if isinstance(store.delete(item.owner_id, item.ref), StoreUnavailable):
                held += 1
            else:
                db.delete(item)
        return f"deleted={len(queued) - held} held={held}"

    return step
