"""Finding the account behind a sign-in, or opening one. One person, one account: a new sign-in
whose provider vouches for the email joins the account that already holds that verified email.
Only verified addresses are ever indexed, so nobody can claim someone else's in advance."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.oauth import Identity
from memory_bank.db.models import LinkedIdentity, User


def _holder(db: Session, email_key: str | None) -> User | None:
    if email_key is None:
        return None
    return db.scalar(select(User).where(User.email_key == email_key))


def sign_ins(db: Session, user_id: uuid.UUID) -> list[str]:
    """The providers that open this account, for the export."""
    query = select(LinkedIdentity.provider).where(LinkedIdentity.user_id == user_id)
    return list(db.scalars(query.order_by(LinkedIdentity.provider)))


def account_for(db: Session, identity: Identity, emails: EmailIndex, now: datetime) -> uuid.UUID:
    email_key = None if identity.verified_email is None else emails.key(identity.verified_email)
    return account_for_key(db, identity, email_key, now)


def account_for_key(
    db: Session, identity: Identity, email_key: str | None, now: datetime
) -> uuid.UUID:
    """`account_for` when only the verified email's key is at hand (an emailed link)."""
    known = db.scalar(
        select(LinkedIdentity).where(
            LinkedIdentity.provider == identity.provider,
            LinkedIdentity.subject == identity.subject,
        )
    )
    if known is not None:
        user = db.get_one(User, known.user_id)
        if user.email_key is None and _holder(db, email_key) is None:
            user.email_key = email_key  # accounts opened before emails were indexed
        return user.id
    holder = _holder(db, email_key)
    if holder is None:
        holder = User(
            id=uuid.uuid4(),
            email_key=email_key,
            display_name=identity.display_name,
            created_at=now,
        )
        db.add(holder)
        db.flush()
    db.add(
        LinkedIdentity(
            provider=identity.provider, subject=identity.subject, user_id=holder.id, created_at=now
        )
    )
    return holder.id
