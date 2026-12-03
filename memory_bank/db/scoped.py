"""Authorization by construction: user data is only reachable through a user id."""

import uuid
from typing import Any, ClassVar, cast

from sqlalchemy import Select, delete, select
from sqlalchemy.orm import Session

from memory_bank.db.models import Base


class UserScopedRepository[M: Base]:
    """Base for every repository of user data. Nothing here can query by id alone.

    Subclasses set `model` to a table with `id` and `user_id` columns."""

    model: ClassVar[type[Any]]

    def __init__(self, session: Session, user_id: uuid.UUID) -> None:
        self._session = session
        self._user_id = user_id

    def _select(self) -> Select[Any]:
        return select(self.model).where(self.model.user_id == self._user_id)

    def _first(self, *criteria: Any) -> M | None:
        return cast("M | None", self._session.scalar(self._select().where(*criteria)))

    def get(self, row_id: object) -> M | None:
        return self._first(self.model.id == row_id)

    def delete(self, row_id: object) -> bool:
        result = self._session.execute(
            delete(self.model).where(self.model.user_id == self._user_id, self.model.id == row_id)
        )
        return bool(getattr(result, "rowcount", 0))
