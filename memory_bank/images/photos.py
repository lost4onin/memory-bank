"""A photo's way in: re-encoded, sealed with its owner's key, checked against the storage
budget, then handed to the image store and charged to the ledger."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from memory_bank.crypto import CryptoError, EnvelopeCipher
from memory_bank.images.pipeline import Processed, Rejection, process_photo
from memory_bank.images.storage import Refusal, StoragePlan, UsageLedger
from memory_bank.images.store import ImageStore, StoreUnavailable


@dataclass(frozen=True)
class Sealed:
    data: bytes


class Photos:
    def __init__(
        self, db: Session, store: ImageStore, plan: StoragePlan, cipher: EnvelopeCipher
    ) -> None:
        self._store = store
        self._plan = plan
        self._cipher = cipher
        self._ledger = UsageLedger(db, plan)

    def seal(self, user_id: uuid.UUID, raw: bytes) -> Sealed | Rejection | Refusal:
        processed = process_photo(raw, self._plan.photo)
        if not isinstance(processed, Processed):
            return processed
        sealed = self._cipher.encrypt(user_id, processed.data)
        refusal = self._ledger.admit(user_id, len(sealed))
        return refusal if refusal is not None else Sealed(sealed)

    def keep(self, user_id: uuid.UUID, photo: Sealed, now: datetime) -> str | StoreUnavailable:
        """Charged to the ledger only once the store has it."""
        ref = self._store.put(user_id, photo.data, now)
        if not isinstance(ref, StoreUnavailable):
            self._ledger.charge(user_id, len(photo.data), now)
        return ref

    def open(self, user_id: uuid.UUID, ref: str) -> bytes | StoreUnavailable | None:
        """The owner's photo as WebP bytes, or None if it is missing or will not decrypt."""
        sealed = self._store.get(user_id, ref)
        if sealed is None or isinstance(sealed, StoreUnavailable):
            return sealed
        plain = self._cipher.decrypt(user_id, sealed)
        return None if isinstance(plain, CryptoError) else plain

    def remove(self, user_id: uuid.UUID, ref: str, now: datetime) -> StoreUnavailable | None:
        return discard(self._store, self._ledger, user_id, ref, now)


def discard(
    store: ImageStore, ledger: UsageLedger, user_id: uuid.UUID, ref: str, now: datetime
) -> StoreUnavailable | None:
    """Deletes a photo and gives its bytes back to the quota. If the store does not answer,
    nothing changes and the same call may work later."""
    sealed = store.get(user_id, ref)
    if isinstance(sealed, StoreUnavailable):
        return sealed
    if sealed is not None:
        refused = store.delete(user_id, ref)
        if refused is not None:
            return refused
        ledger.release(user_id, len(sealed), now)
    return None
