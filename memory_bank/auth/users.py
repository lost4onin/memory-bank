"""Finding the account behind a sign-in, or opening one."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.auth.oauth import Identity
from memory_bank.db.models import User


def account_for(db: Session, identity: Identity, now: datetime) -> uuid.UUID:
    user = db.scalar(
        select(User).where(
            User.provider == identity.provider, User.provider_user_id == identity.subject
        )
    )
    if user is None:
        user = User(
            id=uuid.uuid4(),
            provider=identity.provider,
            provider_user_id=identity.subject,
            display_name=identity.display_name,
            created_at=now,
        )
        db.add(user)
    return user.id
