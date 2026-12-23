"""Extend user_preferences with confidence, evidence_count, last_observed_at, and created_at.

Revision ID: 0005_extend_user_preferences
Revises: 0004_revoked_tokens
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_extend_user_preferences"
down_revision: str | None = "0004_revoked_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_preferences", sa.Column("confidence", sa.Float(), nullable=True))
    op.add_column(
        "user_preferences",
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "user_preferences",
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "user_preferences",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_check_constraint(
        "confidence_range",
        "user_preferences",
        "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
    )
    op.create_check_constraint(
        "evidence_count_nonneg",
        "user_preferences",
        "evidence_count >= 0",
    )
    op.create_index("idx_user_preferences_user_source", "user_preferences", ["user_id", "source"])


def downgrade() -> None:
    op.drop_index("idx_user_preferences_user_source", table_name="user_preferences")
    op.drop_constraint("ck_user_preferences_evidence_count_nonneg", "user_preferences", type_="check")
    op.drop_constraint("ck_user_preferences_confidence_range", "user_preferences", type_="check")
    op.drop_column("user_preferences", "created_at")
    op.drop_column("user_preferences", "last_observed_at")
    op.drop_column("user_preferences", "evidence_count")
    op.drop_column("user_preferences", "confidence")
