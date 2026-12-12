"""Engine and session factory. Postgres uses NullPool: serverless functions and
the pooled Neon endpoint already pool connections."""

from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool


def limit_statements(connection: Connection) -> None:
    """Per transaction: Neon's pooled endpoint refuses the limit as a startup option."""
    connection.exec_driver_sql("SET LOCAL statement_timeout = 8000")


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url)

        @event.listens_for(engine, "connect")
        def _foreign_keys_on(dbapi_connection: Any, _: Any) -> None:
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

        return engine
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 5})
    event.listen(engine, "begin", limit_statements)
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
