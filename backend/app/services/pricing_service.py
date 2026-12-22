"""Pure integer-INR pricing engine for cart subtotal, fees, taxes, and price-drift detection."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.cart import PriceDeltaResponse


@dataclass(frozen=True)
class PricedLineItem:
    dish_id: str
    name: str
    snapshot_unit_price_inr: int
    live_unit_price_inr: int
    quantity: int
    line_total_inr: int
    price_changed: bool


@dataclass(frozen=True)
class CartPricingResult:
    items: list[PricedLineItem]
    subtotal_inr: int
    delivery_fee_inr: int
    tax_inr: int
    grand_total_inr: int
    price_changed: bool
    price_deltas: list[PriceDeltaResponse]


def calculate_tax_inr(subtotal_inr: int, tax_rate_bps: int) -> int:
    """Compute integer-INR tax using half-up rounding from basis points (100 bps = 1%)."""
    if subtotal_inr <= 0 or tax_rate_bps <= 0:
        return 0
    return (subtotal_inr * tax_rate_bps + 5000) // 10000


def compute_cart_pricing(
    raw_items: list[tuple[str, str, int, int, int]],
    *,
    delivery_fee_inr: int,
    tax_rate_bps: int,
) -> CartPricingResult:
    """Compute authoritative server-side totals from live dish prices.

    raw_items entries: (dish_id, dish_name, snapshot_unit_price_inr, live_unit_price_inr, quantity)
    Never mutates stored snapshots; reports drift via price_changed + price_deltas.
    """
    priced: list[PricedLineItem] = []
    deltas: list[PriceDeltaResponse] = []
    subtotal = 0

    for dish_id, name, snapshot_price, live_price, qty in raw_items:
        changed = live_price != snapshot_price
        line_total = live_price * qty
        subtotal += line_total
        priced.append(
            PricedLineItem(
                dish_id=dish_id,
                name=name,
                snapshot_unit_price_inr=snapshot_price,
                live_unit_price_inr=live_price,
                quantity=qty,
                line_total_inr=line_total,
                price_changed=changed,
            )
        )
        if changed:
            deltas.append(
                PriceDeltaResponse(
                    dish_id=dish_id,
                    name=name,
                    previous_unit_price_inr=snapshot_price,
                    current_unit_price_inr=live_price,
                )
            )

    fee = delivery_fee_inr if priced else 0
    tax = calculate_tax_inr(subtotal, tax_rate_bps) if priced else 0
    grand_total = subtotal + fee + tax

    return CartPricingResult(
        items=priced,
        subtotal_inr=subtotal,
        delivery_fee_inr=fee,
        tax_inr=tax,
        grand_total_inr=grand_total,
        price_changed=bool(deltas),
        price_deltas=deltas,
    )
