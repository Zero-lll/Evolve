"""Private, confirmed personal memory. Legacy rows stay unconfirmed."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

revision = "0034"
down_revision = "0033"


def upgrade():
    op.add_column("agent_proposals", sa.Column("coach_basis", JSONB(none_as_null=True)))
    op.add_column("agent_memories", sa.Column("kind", sa.String(20)))
    for name in ("occurred_at", "valid_until", "confirmed_at"):
        op.add_column("agent_memories", sa.Column(name, sa.DateTime(timezone=True)))
    for name in ("source_event_id", "replaces_id"):
        op.add_column("agent_memories", sa.Column(name, sa.String()))
    op.add_column(
        "agent_memories", sa.Column("version", sa.Integer(), nullable=False, server_default="1")
    )
    op.add_column("agent_memories", sa.Column("embedding", Vector(512)))


def downgrade():
    raise RuntimeError("Retain private memory and decision evidence during app rollback.")
