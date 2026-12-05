"""featured threads for the landing-page showcase

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04 23:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("featured_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_sessions_featured",
        "sessions",
        ["featured_at"],
        postgresql_where=sa.text("featured_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_sessions_featured", table_name="sessions")
    op.drop_column("sessions", "featured_at")
