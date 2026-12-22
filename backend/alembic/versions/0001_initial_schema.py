"""Initial Stage 1 schema (16 PostgreSQL-native tables + constraints).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Ensure pgcrypto is available for gen_random_uuid() on PostgreSQL < 13 (built-in on 13+).
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    # Explicit PostgreSQL native enums (matching docs/stage-1/DATA_MODEL.md)
    profile_diet_enum = postgresql.ENUM(
        "veg", "jain", "eggetarian", "nonveg", name="profile_diet_enum", create_type=False
    )
    dish_veg_type_enum = postgresql.ENUM(
        "veg", "egg", "nonveg", name="dish_veg_type_enum", create_type=False
    )
    order_status_enum = postgresql.ENUM(
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED",
        name="order_status_enum", create_type=False,
    )
    confirmation_status_enum = postgresql.ENUM(
        "PENDING", "CONSUMED", "INVALIDATED", "EXPIRED",
        name="confirmation_status_enum", create_type=False,
    )
    message_role_enum = postgresql.ENUM(
        "user", "assistant", "tool", "system", name="message_role_enum", create_type=False
    )

    bind = op.get_bind()
    profile_diet_enum.create(bind, checkfirst=True)
    dish_veg_type_enum.create(bind, checkfirst=True)
    order_status_enum.create(bind, checkfirst=True)
    confirmation_status_enum.create(bind, checkfirst=True)
    message_role_enum.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=True),
        sa.Column("is_eval_user", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "addresses",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(64), nullable=False),
        sa.Column("street_line", sa.Text(), nullable=False),
        sa.Column("city", sa.String(64), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="ck_addresses_lat_range"),
        sa.CheckConstraint("lng BETWEEN -180 AND 180", name="ck_addresses_lng_range"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_addresses_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_addresses"),
        sa.UniqueConstraint("id", "user_id", name="uq_addresses_id_user"),
    )
    op.create_index("idx_addresses_user_id", "addresses", ["user_id"])

    op.create_table(
        "user_profiles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("diet", profile_diet_enum, nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("city", sa.String(64), nullable=False),
        sa.Column("budget_inr", sa.Integer(), nullable=True),
        sa.Column("default_address_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("budget_inr IS NULL OR budget_inr > 0", name="ck_user_profiles_budget_positive"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_profiles_user_id_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["default_address_id", "user_id"],
            ["addresses.id", "addresses.user_id"],
            name="fk_user_profiles_default_addr",
            ondelete="SET NULL (default_address_id)",
        ),
        sa.PrimaryKeyConstraint("user_id", name="pk_user_profiles"),
    )

    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("city", sa.String(64), nullable=False),
        sa.Column("cuisine", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("open_hours", sa.String(16), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="ck_restaurants_lat_range"),
        sa.CheckConstraint("lng BETWEEN -180 AND 180", name="ck_restaurants_lng_range"),
        sa.CheckConstraint("rating BETWEEN 0.0 AND 5.0", name="ck_restaurants_rating_range"),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band_range"),
        sa.PrimaryKeyConstraint("id", name="pk_restaurants"),
    )
    op.create_index("idx_restaurants_city_cuisine_open", "restaurants", ["city", "cuisine", "is_open"])
    op.create_index("idx_restaurants_rating", "restaurants", [sa.text("rating DESC")])

    op.create_table(
        "dishes",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("restaurant_id", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("veg_type", dish_veg_type_enum, nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("price_inr", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False),
        sa.CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="ck_dishes_jain_requires_veg"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dishes_spice_level_range"),
        sa.CheckConstraint("price_inr > 0", name="ck_dishes_price_positive"),
        sa.CheckConstraint("prep_minutes > 0", name="ck_dishes_prep_positive"),
        sa.CheckConstraint("rating BETWEEN 0.0 AND 5.0", name="ck_dishes_rating_range"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name="fk_dishes_restaurant_id_restaurants", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dishes"),
    )
    op.create_index("idx_dishes_restaurant_id", "dishes", ["restaurant_id"])
    op.create_index("idx_dishes_veg_jain_price", "dishes", ["veg_type", "jain_friendly", "price_inr"])
    op.create_index("idx_dishes_allergens_gin", "dishes", ["allergens"], postgresql_using="gin")

    op.create_table(
        "carts",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(16), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_carts_version_positive"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], name="fk_carts_restaurant_id_restaurants"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_carts_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_carts"),
        sa.UniqueConstraint("user_id", name="uq_carts_user_id"),
    )

    op.create_table(
        "cart_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cart_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dish_id", sa.String(16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_snapshot_inr", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("quantity > 0 AND quantity <= 50", name="ck_cart_items_quantity_range"),
        sa.CheckConstraint("unit_price_snapshot_inr > 0", name="ck_cart_items_unit_price_positive"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], name="fk_cart_items_cart_id_carts", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], name="fk_cart_items_dish_id_dishes"),
        sa.PrimaryKeyConstraint("id", name="pk_cart_items"),
        sa.UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
    )

    op.create_table(
        "order_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", postgresql.CHAR(64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cart_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("restaurant_id", sa.String(16), nullable=False),
        sa.Column("subtotal_inr", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_inr", sa.Integer(), nullable=False),
        sa.Column("tax_inr", sa.Integer(), nullable=False),
        sa.Column("grand_total_inr", sa.Integer(), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column("location_source", sa.String(32), nullable=False),
        sa.Column("requires_high_value_approval", sa.Boolean(), nullable=False),
        sa.Column("status", confirmation_status_enum, server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("subtotal_inr > 0", name="ck_order_confirmations_subtotal_positive"),
        sa.CheckConstraint("delivery_fee_inr >= 0", name="ck_order_confirmations_delivery_fee_nonneg"),
        sa.CheckConstraint("tax_inr >= 0", name="ck_order_confirmations_tax_nonneg"),
        sa.CheckConstraint("grand_total_inr > 0", name="ck_order_confirmations_grand_total_positive"),
        sa.CheckConstraint("eta_minutes > 0", name="ck_order_confirmations_eta_positive"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], name="fk_order_confirmations_cart_id_carts", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name="fk_order_confirmations_restaurant_id_restaurants"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_order_confirmations_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_order_confirmations"),
        sa.UniqueConstraint("token_hash", name="uq_order_confirmations_token_hash"),
    )
    op.create_index("idx_confirmations_user_status", "order_confirmations", ["user_id", "status"])
    op.create_index("idx_confirmations_cart_version", "order_confirmations", ["cart_id", "cart_version"])

    op.create_table(
        "high_value_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("approval_token_hash", postgresql.CHAR(64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("confirmation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("approved_total_inr", sa.Integer(), nullable=False),
        sa.Column("status", confirmation_status_enum, server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("approved_total_inr > 2000", name="ck_high_value_approvals_approved_total_gt_2000"),
        sa.ForeignKeyConstraint(
            ["confirmation_id"],
            ["order_confirmations.id"],
            name="fk_high_value_approvals_confirmation_id_order_confirmations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_high_value_approvals_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_high_value_approvals"),
        sa.UniqueConstraint("approval_token_hash", name="uq_high_value_approvals_approval_token_hash"),
        sa.UniqueConstraint("confirmation_id", name="uq_hv_approval_confirmation"),
    )
    op.create_index("idx_hv_approvals_user_status", "high_value_approvals", ["user_id", "status"])

    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(16), nullable=False),
        sa.Column("confirmation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("high_value_approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("status", order_status_enum, server_default=sa.text("'PLACED'"), nullable=False),
        sa.Column("subtotal_inr", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_inr", sa.Integer(), nullable=False),
        sa.Column("tax_inr", sa.Integer(), nullable=False),
        sa.Column("grand_total_inr", sa.Integer(), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column("delivery_city", sa.String(64), nullable=False),
        sa.Column("delivery_address_snapshot", sa.Text(), nullable=True),
        sa.Column("delivery_lat", sa.Double(), nullable=False),
        sa.Column("delivery_lng", sa.Double(), nullable=False),
        sa.Column("location_source", sa.String(32), nullable=False),
        sa.Column("high_value_approved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("next_transition_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("subtotal_inr > 0", name="ck_orders_subtotal_positive"),
        sa.CheckConstraint("delivery_fee_inr >= 0", name="ck_orders_delivery_fee_nonneg"),
        sa.CheckConstraint("tax_inr >= 0", name="ck_orders_tax_nonneg"),
        sa.CheckConstraint("grand_total_inr > 0", name="ck_orders_grand_total_positive"),
        sa.CheckConstraint("eta_minutes > 0", name="ck_orders_eta_positive"),
        sa.CheckConstraint(
            "grand_total_inr <= 2000 OR (high_value_approved = true AND high_value_approval_id IS NOT NULL)",
            name="ck_orders_high_value_approval_required",
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id"], ["order_confirmations.id"], name="fk_orders_confirmation_id_order_confirmations"
        ),
        sa.ForeignKeyConstraint(
            ["high_value_approval_id"],
            ["high_value_approvals.id"],
            name="fk_orders_high_value_approval_id_high_value_approvals",
        ),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], name="fk_orders_restaurant_id_restaurants"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_orders_user_id_users", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_orders"),
        sa.UniqueConstraint("confirmation_id", name="uq_orders_confirmation_id"),
        sa.UniqueConstraint("high_value_approval_id", name="uq_orders_high_value_approval_id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_orders_user_idempotency"),
    )
    op.create_index("idx_orders_user_created", "orders", ["user_id", sa.text("created_at DESC")])
    op.create_index(
        "idx_orders_sim_due",
        "orders",
        ["status", "next_transition_at"],
        postgresql_where=sa.text("next_transition_at IS NOT NULL"),
    )

    op.create_table(
        "order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dish_id", sa.String(16), nullable=False),
        sa.Column("dish_name_snapshot", sa.String(160), nullable=False),
        sa.Column("veg_type_snapshot", dish_veg_type_enum, nullable=False),
        sa.Column("jain_friendly_snapshot", sa.Boolean(), nullable=False),
        sa.Column("allergens_snapshot", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("unit_price_inr", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_inr", sa.Integer(), nullable=False),
        sa.CheckConstraint("unit_price_inr > 0", name="ck_order_items_unit_price_positive"),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        sa.CheckConstraint("line_total_inr = unit_price_inr * quantity", name="ck_order_items_line_total_exact"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], name="fk_order_items_dish_id_dishes"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name="fk_order_items_order_id_orders", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_order_items"),
    )

    op.create_table(
        "order_status_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", order_status_enum, nullable=True),
        sa.Column("to_status", order_status_enum, nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_order_status_events_order_id_orders", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_order_status_events"),
        sa.UniqueConstraint("order_id", "to_status", name="uq_order_events_order_to_status"),
    )
    op.create_index("idx_order_events_order_created", "order_status_events", ["order_id", "created_at"])

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_conversations_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
    )
    op.create_index("idx_conversations_user_updated", "conversations", ["user_id", sa.text("updated_at DESC")])

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", message_role_enum, nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tool_calls_json", postgresql.JSONB(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], name="fk_messages_conversation_id_conversations", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
    )
    op.create_index("idx_messages_conversation_created", "messages", ["conversation_id", "created_at"])

    op.create_table(
        "user_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pref_key", sa.String(64), nullable=False),
        sa.Column("pref_value", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_preferences_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_user_preferences"),
        sa.UniqueConstraint("user_id", "pref_key", name="uq_user_pref_key"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=True),
        sa.Column("resource_id", sa.String(128), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("trace_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_audit_logs_user_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index("idx_audit_user_created", "audit_logs", ["user_id", sa.text("created_at DESC")])
    op.create_index("idx_audit_action_created", "audit_logs", ["action", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("user_preferences")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("order_status_events")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("high_value_approvals")
    op.drop_table("order_confirmations")
    op.drop_table("cart_items")
    op.drop_table("carts")
    op.drop_table("dishes")
    op.drop_table("restaurants")
    op.drop_table("user_profiles")
    op.drop_table("addresses")
    op.drop_table("users")

    bind = op.get_bind()
    for enum_name in (
        "message_role_enum",
        "confirmation_status_enum",
        "order_status_enum",
        "dish_veg_type_enum",
        "profile_diet_enum",
    ):
        postgresql.ENUM(name=enum_name).drop(bind, checkfirst=True)
