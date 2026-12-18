"""Opt-in, local-only lifecycle metrics."""

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"


def upgrade():
    op.create_table(
        "evolve_events",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("flow", sa.String(80)),
        sa.Column("source", sa.String(20)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("cohort", sa.String(12), nullable=False),
    )
    op.create_index("ix_evolve_event_subject_time", "evolve_events", ["user_id", "at"])


def downgrade():
    op.drop_table("evolve_events")
