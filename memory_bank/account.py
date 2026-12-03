"""Leaving with your data, or leaving altogether."""

import io
import json
import uuid
import zipfile
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from memory_bank.archive import Entry
from memory_bank.db.models import User


def export_zip(user: User, entries: Sequence[Entry], now: datetime) -> bytes:
    """A zip with `answers.json` and `account.json`. Photos join it once they exist."""
    answers = [
        {
            "date": e.day.isoformat(),
            "tone": e.tone.value,
            "question": e.question,
            "skipped": e.skipped,
            "answer": e.text,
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
    return buffer.getvalue()


def delete_account(db: Session, user_id: uuid.UUID) -> None:
    """Hard delete in the caller's transaction. Every table of user data cascades
    from `users`, so one statement removes all of it or none of it."""
    db.execute(delete(User).where(User.id == user_id))
