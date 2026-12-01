"""Alembic runs migrations online against the URL from typed settings
(or an engine handed in by tests through config attributes)."""

from alembic import context
from sqlalchemy import Engine

from memory_bank.db.engine import make_engine
from memory_bank.db.models import Base
from memory_bank.settings import Settings

engine: Engine = context.config.attributes.get("engine") or make_engine(Settings().database_url)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
