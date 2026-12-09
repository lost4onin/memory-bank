"""Leaving with your data, or leaving altogether."""

import io
import json
import uuid
import zipfile
from collections.abc import Mapping, Sequence
from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from memory_bank.archive import Entry
from memory_bank.db.models import User
from memory_bank.images.storage import UsageLedger


def export_zip(
    user: User, entries: Sequence[Entry], photos: Mapping[uuid.UUID, bytes], now: datetime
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
        "signed_in_with": user.provider,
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
    it held goes back to everyone in the same transaction."""
    ledger.forget(user_id, now)
    db.execute(delete(User).where(User.id == user_id))
