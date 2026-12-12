import os
import uuid
from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from memory_bank.db.engine import limit_statements, make_engine
from memory_bank.db.models import (
    Answer,
    AnswerKind,
    Assignment,
    Base,
    LinkedIdentity,
    Question,
    QuestionSource,
    QuestionStatus,
    SessionRow,
    User,
)
from memory_bank.db.scoped import UserScopedRepository
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.conftest import ROOT, migrate

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class Answers(UserScopedRepository[Answer]):
    model = Answer


def _user(db: Session, name: str) -> User:
    user = User(id=uuid.uuid4(), display_name=name, created_at=NOW)
    db.add(user)
    db.flush()
    return user


def _answer(db: Session, user: User) -> Answer:
    question = db.scalar(select(Question).limit(1))
    if question is None:
        question = Question(
            text="What did you eat?",
            tone=Tone.FUNNY,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW,
        )
        db.add(question)
        db.flush()
    assignment = Assignment(user_id=user.id, question_id=question.id, assigned_on=date(2026, 12, 1))
    db.add(assignment)
    db.flush()
    answer = Answer(
        id=uuid.uuid4(),
        user_id=user.id,
        question_id=question.id,
        assignment_id=assignment.id,
        kind=AnswerKind.TEXT,
        text_ciphertext=b"\x01opaque",
        created_at=NOW,
        expires_at=NOW,
    )
    db.add(answer)
    db.flush()
    return answer


def _assert_migrations_match_models(engine: Engine) -> None:
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_migrations_build_exactly_the_models(engine: Engine) -> None:
    _assert_migrations_match_models(engine)


@pytest.mark.postgres
@pytest.mark.skipif("TEST_DATABASE_URL" not in os.environ, reason="no Postgres configured")
def test_migrations_match_models_on_postgres() -> None:
    settings = Settings(_env_file=None, database_url=os.environ["TEST_DATABASE_URL"])  # type: ignore[call-arg]
    engine = make_engine(settings.database_url)
    migrate(engine)
    _assert_migrations_match_models(engine)
    with engine.connect() as connection:
        assert connection.scalar(text("SHOW statement_timeout")) == "8s"


def test_postgres_startup_carries_nothing_a_pooler_refuses() -> None:
    engine = make_engine("postgresql+psycopg://u:p@localhost/x")
    sent: dict[str, object] = {}

    @event.listens_for(engine, "do_connect")
    def _capture(
        _dialect: object, _record: object, _args: object, params: dict[str, object]
    ) -> None:
        sent.update(params)
        raise ConnectionRefusedError

    with pytest.raises(ConnectionRefusedError):
        engine.connect()
    assert "options" not in sent
    assert sent["connect_timeout"] == 5
    assert event.contains(engine, "begin", limit_statements)


def test_scoped_repository_hides_other_users_rows(db: Session) -> None:
    alice, bob = _user(db, "alice"), _user(db, "bob")
    answer = _answer(db, alice)
    assert Answers(db, alice.id).get(answer.id) is answer
    assert Answers(db, bob.id).get(answer.id) is None
    assert Answers(db, bob.id).delete(answer.id) is False
    assert Answers(db, alice.id).delete(answer.id) is True


def test_deleting_a_user_cascades_to_their_data(db: Session) -> None:
    alice = _user(db, "alice")
    _answer(db, alice)
    db.delete(alice)
    db.flush()
    assert db.scalar(select(func.count()).select_from(Answer)) == 0
    assert db.scalar(select(func.count()).select_from(Assignment)) == 0


def test_one_assignment_per_user_per_day(db: Session) -> None:
    alice = _user(db, "alice")
    _answer(db, alice)
    question_id = db.scalars(select(Question.id)).one()
    db.add(Assignment(user_id=alice.id, question_id=question_id, assigned_on=date(2026, 12, 1)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_tone_column_rejects_unknown_values(db: Session) -> None:
    with pytest.raises(IntegrityError):
        db.connection().exec_driver_sql(
            "INSERT INTO questions (text, tone, source, status, created_at) "
            "VALUES ('?', 'spooky', 'seed', 'active', '2026-12-01')"
        )


def test_readyz_reports_database_health(settings: Settings, engine: Engine) -> None:
    assert TestClient(create_app(settings)).get("/readyz").status_code == 200
    broken = Settings(  # type: ignore[call-arg]
        _env_file=None, environment="test", database_url="sqlite:///Z:/no/such/dir/x.db"
    )
    response = TestClient(create_app(broken)).get("/readyz")
    assert response.status_code == 503
    assert response.json()["error"]["kind"] == "unavailable"


def test_timestamps_come_back_aware_and_utc(db: Session) -> None:
    user = _user(db, "tz")
    db.commit()
    db.expire_all()
    loaded = db.scalar(select(User).where(User.id == user.id))
    assert loaded is not None
    assert loaded.created_at == NOW
    assert loaded.created_at.tzinfo is UTC


def test_naive_timestamps_are_refused(db: Session) -> None:
    db.add(
        User(
            id=uuid.uuid4(),
            display_name="naive",
            created_at=datetime(2026, 1, 1),
        )
    )
    with pytest.raises(StatementError):
        db.commit()


def test_migration_5_moves_each_sign_in_to_identities(settings: Settings) -> None:
    engine = make_engine(settings.database_url)
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["engine"] = engine
    command.upgrade(config, "0004")
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, provider, provider_user_id, display_name, time_zone,"
                " created_at, tone_setting, push_enabled)"
                " VALUES (:id, 'google', 'g-1', 'Ada', 'UTC', :at, 'mixed', false)"
            ),
            {"id": user_id.hex, "at": "2026-12-01 09:00:00+00:00"},
        )
        connection.execute(
            text("INSERT INTO sessions VALUES ('s1', :id, :at, :at)"),
            {"id": user_id.hex, "at": "2026-12-01 09:00:00+00:00"},
        )
    command.upgrade(config, "head")
    with Session(engine) as db:
        row = db.scalars(select(LinkedIdentity)).one()
        assert (row.provider, row.subject, row.user_id) == ("google", "g-1", user_id)
        assert db.get_one(User, user_id).email_key is None
        # Rebuilding `users` must not cascade into its children, and foreign keys come back on.
        assert db.get_one(SessionRow, "s1").user_id == user_id
        assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()
