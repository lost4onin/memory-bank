"""Alembic runs migrations online against the URL from typed settings
(or an engine handed in by tests through config attributes)."""

from alembic import context
from sqlalchemy import Engine

from memory_bank.db.engine import make_engine
from memory_bank.db.models import Base
from memory_bank.settings import Settings

engine: Engine = context.config.attributes.get("engine") or make_engine(Settings().database_url)

# A batch migration rebuilds a SQLite table; with foreign keys on, dropping the old copy would
# cascade into every child row. SQLite only takes the switch outside a transaction.
sqlite = engine.dialect.name == "sqlite"

with engine.connect() as connection:
    if sqlite:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
    try:
        context.configure(
            connection=connection, target_metadata=Base.metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
    finally:
        if sqlite:
            connection.rollback()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()
