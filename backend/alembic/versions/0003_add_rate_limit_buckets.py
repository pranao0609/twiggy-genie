"""Add PostgreSQL-backed rate_limit_buckets table for multi-worker safe limiting.

Revision ID: 0003_rate_limit_buckets
Revises: 0002_fix_ck_names
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_rate_limit_buckets"
down_revision: str | None = "0002_fix_ck_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_buckets",
        sa.Column("bucket_key", sa.String(160), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("count > 0", name="count_positive"),
        sa.PrimaryKeyConstraint("bucket_key", "window_start", name="pk_rate_limit_buckets"),
    )
    op.create_index("idx_rate_limit_expires_at", "rate_limit_buckets", ["expires_at"])


def downgrade() -> None:
    op.drop_table("rate_limit_buckets")
