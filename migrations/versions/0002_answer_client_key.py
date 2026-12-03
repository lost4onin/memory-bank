"""Answers remember the client's idempotency key, unique per user.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("answers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("client_key", sa.Uuid(), nullable=True))
        batch_op.create_unique_constraint("uq_answers_user_client_key", ["user_id", "client_key"])
