"""session share token

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04 21:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("share_token", sa.String(length=32), nullable=True))
    op.create_index("ix_sessions_share_token", "sessions", ["share_token"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_sessions_share_token", table_name="sessions")
    op.drop_column("sessions", "share_token")
