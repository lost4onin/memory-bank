"""Leaving with your data, or leaving altogether."""

import io
import json
import uuid
import zipfile
from collections.abc import Mapping, Sequence
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from memory_bank.archive import Entry
from memory_bank.db.models import Answer, User
from memory_bank.images.storage import UsageLedger
from memory_bank.images.trash import throw_away


def export_zip(
    user: User,
    signed_in_with: Sequence[str],
    entries: Sequence[Entry],
    photos: Mapping[uuid.UUID, bytes],
    now: datetime,
) -> bytes:
    """A zip with `answers.json`, `account.json` and `photos/<date>.webp` for each photo."""

    def photo_name(entry: Entry) -> str | None:
        found = entry.answer_id is not None and entry.answer_id in photos
        return f"photos/{entry.day.isoformat()}.webp" if found else None

    answers = [
        {
            "date": e.day.isoformat(),
            "tone": e.tone.value,
            "question": e.question,
            "skipped": e.skipped,
            "answer": e.text,
            "photo": photo_name(e),
            "expires_in_days": e.expires_in_days,
        }
        for e in entries
    ]
    account = {
        "display_name": user.display_name,
        "signed_in_with": list(signed_in_with),
        "joined": user.created_at.isoformat(),
        "tone_setting": user.tone_setting.value,
        "exported_at": now.isoformat(),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("answers.json", json.dumps(answers, ensure_ascii=False, indent=2))
        archive.writestr("account.json", json.dumps(account, ensure_ascii=False, indent=2))
        for entry in entries:
            name = photo_name(entry)
            if name is not None and entry.answer_id is not None:
                archive.writestr(name, photos[entry.answer_id], zipfile.ZIP_STORED)
    return buffer.getvalue()


def delete_account(db: Session, ledger: UsageLedger, user_id: uuid.UUID, now: datetime) -> None:
    """Hard delete in the caller's transaction. Every table of user data cascades
    from `users`, so one statement removes all of it or none of it; the photo space
    it held goes back to everyone in the same transaction. Its photos are queued for the
    image store, which the transaction cannot reach."""
    refs = db.scalars(
        select(Answer.image_ref).where(Answer.user_id == user_id, Answer.image_ref.is_not(None))
    ).all()
    throw_away(db, user_id, [ref for ref in refs if ref is not None], now)
    ledger.forget(user_id, now)
    db.execute(delete(User).where(User.id == user_id))
