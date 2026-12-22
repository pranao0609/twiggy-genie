"""Stage 7 authenticated Cart Management REST API router (M2.4, M2.6)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.cart import AddCartItemRequest, CartSnapshotResponse, UpdateCartItemRequest
from app.services.cart_service import (
    add_item_to_cart,
    clear_cart,
    get_cart,
    remove_cart_item,
    update_cart_item_quantity,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartSnapshotResponse)
def read_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartSnapshotResponse:
    return get_cart(db, current_user)


@router.post("/items", response_model=CartSnapshotResponse)
def post_cart_item(
    payload: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartSnapshotResponse:
    # REST human callers may pass acknowledge_uncertain_allergen=true;
    # future MCP add_to_cart MUST pass allow_uncertain_ack=False.
    return add_item_to_cart(db, current_user, payload, allow_uncertain_ack=True)


@router.patch("/items/{dish_id}", response_model=CartSnapshotResponse)
def patch_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartSnapshotResponse:
    return update_cart_item_quantity(db, current_user, dish_id, payload)


@router.delete("/items/{dish_id}", response_model=CartSnapshotResponse)
def delete_cart_item(
    dish_id: str,
    expected_version: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartSnapshotResponse:
    return remove_cart_item(db, current_user, dish_id, expected_version=expected_version)


@router.delete("", response_model=CartSnapshotResponse)
def delete_cart(
    expected_version: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartSnapshotResponse:
    return clear_cart(db, current_user, expected_version=expected_version)
