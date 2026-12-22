"""Rename doubled check constraint names created by 0001_initial_schema.

Revision ID: 0002_fix_ck_names
Revises: 0001_initial_schema
Create Date: 2026-12-22

Safe for both already-migrated databases and fresh databases upgrading
from 0001_initial_schema -> 0002_fix_ck_names. Preserves migration history.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_fix_ck_names"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# (table_name, doubled_name_from_0001, target_orm_metadata_name)
CHECK_CONSTRAINT_RENAMES: list[tuple[str, str, str]] = [
    ("addresses", "ck_addresses_ck_addresses_lat_range", "ck_addresses_lat_range"),
    ("addresses", "ck_addresses_ck_addresses_lng_range", "ck_addresses_lng_range"),
    ("user_profiles", "ck_user_profiles_ck_user_profiles_budget_positive", "ck_user_profiles_budget_positive"),
    ("restaurants", "ck_restaurants_ck_restaurants_lat_range", "ck_restaurants_lat_range"),
    ("restaurants", "ck_restaurants_ck_restaurants_lng_range", "ck_restaurants_lng_range"),
    ("restaurants", "ck_restaurants_ck_restaurants_rating_range", "ck_restaurants_rating_range"),
    ("restaurants", "ck_restaurants_ck_restaurants_price_band_range", "ck_restaurants_price_band_range"),
    ("dishes", "ck_dishes_ck_dishes_jain_requires_veg", "ck_dishes_jain_requires_veg"),
    ("dishes", "ck_dishes_ck_dishes_spice_level_range", "ck_dishes_spice_level_range"),
    ("dishes", "ck_dishes_ck_dishes_price_positive", "ck_dishes_price_positive"),
    ("dishes", "ck_dishes_ck_dishes_prep_positive", "ck_dishes_prep_positive"),
    ("dishes", "ck_dishes_ck_dishes_rating_range", "ck_dishes_rating_range"),
    ("carts", "ck_carts_ck_carts_version_positive", "ck_carts_version_positive"),
    ("cart_items", "ck_cart_items_ck_cart_items_quantity_range", "ck_cart_items_quantity_range"),
    ("cart_items", "ck_cart_items_ck_cart_items_unit_price_positive", "ck_cart_items_unit_price_positive"),
    (
        "order_confirmations",
        "ck_order_confirmations_ck_order_confirmations_subtotal_positive",
        "ck_order_confirmations_subtotal_positive",
    ),
    (
        "order_confirmations",
        "ck_order_confirmations_ck_order_confirmations_delivery__74fd",
        "ck_order_confirmations_delivery_fee_nonneg",
    ),
    (
        "order_confirmations",
        "ck_order_confirmations_ck_order_confirmations_tax_nonneg",
        "ck_order_confirmations_tax_nonneg",
    ),
    (
        "order_confirmations",
        "ck_order_confirmations_ck_order_confirmations_grand_tot_baf7",
        "ck_order_confirmations_grand_total_positive",
    ),
    (
        "order_confirmations",
        "ck_order_confirmations_ck_order_confirmations_eta_positive",
        "ck_order_confirmations_eta_positive",
    ),
    (
        "high_value_approvals",
        "ck_high_value_approvals_ck_high_value_approvals_approve_5aaa",
        "ck_high_value_approvals_approved_total_gt_2000",
    ),
    ("orders", "ck_orders_ck_orders_subtotal_positive", "ck_orders_subtotal_positive"),
    ("orders", "ck_orders_ck_orders_delivery_fee_nonneg", "ck_orders_delivery_fee_nonneg"),
    ("orders", "ck_orders_ck_orders_tax_nonneg", "ck_orders_tax_nonneg"),
    ("orders", "ck_orders_ck_orders_grand_total_positive", "ck_orders_grand_total_positive"),
    ("orders", "ck_orders_ck_orders_eta_positive", "ck_orders_eta_positive"),
    ("orders", "ck_orders_ck_orders_high_value_approval_required", "ck_orders_high_value_approval_required"),
    ("order_items", "ck_order_items_ck_order_items_unit_price_positive", "ck_order_items_unit_price_positive"),
    ("order_items", "ck_order_items_ck_order_items_quantity_positive", "ck_order_items_quantity_positive"),
    ("order_items", "ck_order_items_ck_order_items_line_total_exact", "ck_order_items_line_total_exact"),
]


def _rename_if_exists(table: str, old_name: str, new_name: str) -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE t.relname = '{table}'
                  AND c.conname = '{old_name}'
                  AND n.nspname = current_schema()
            ) THEN
                ALTER TABLE {table} RENAME CONSTRAINT {old_name} TO {new_name};
            END IF;
        END $$;
        """
    )


def upgrade() -> None:
    for table, old_name, new_name in CHECK_CONSTRAINT_RENAMES:
        _rename_if_exists(table, old_name, new_name)


def downgrade() -> None:
    for table, old_name, new_name in reversed(CHECK_CONSTRAINT_RENAMES):
        _rename_if_exists(table, new_name, old_name)
