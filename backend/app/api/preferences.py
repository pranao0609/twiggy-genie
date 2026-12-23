"""Authenticated REST API for Stage 15 Preference Memory & Completed Order History (G2)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_auth
from app.db.models import User
from app.db.session import get_db
from app.schemas.preferences import (
    FavoritesHistoryResponse,
    HistoricalOrderDetail,
    HistoricalOrderSummary,
    PreferencesSummaryResponse,
    UpdatePreferencesRequest,
)
from app.services import preference_service

router = APIRouter(tags=["preferences"])


@router.get("/api/preferences", response_model=PreferencesSummaryResponse)
def get_preferences(
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> PreferencesSummaryResponse:
    user, _ = auth
    return preference_service.get_user_preferences_summary(db, user)


@router.patch("/api/preferences", response_model=PreferencesSummaryResponse)
def patch_preferences(
    payload: UpdatePreferencesRequest,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> PreferencesSummaryResponse:
    user, _ = auth
    return preference_service.update_explicit_preferences(db, user, payload)


@router.delete("/api/preferences", status_code=204)
def delete_preferences(
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> Response:
    user, _ = auth
    preference_service.clear_user_preferences(db, user)
    return Response(status_code=204)


@router.get("/api/orders/history", response_model=list[HistoricalOrderSummary])
def get_order_history(
    restaurant_id: str | None = Query(default=None, pattern=r"^R[0-9]{3}$"),
    limit: int = Query(default=20, ge=1, le=50),
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[HistoricalOrderSummary]:
    user, _ = auth
    return preference_service.get_completed_order_history(
        db, user, restaurant_id=restaurant_id, limit=limit
    )


@router.get("/api/orders/history/favorites", response_model=FavoritesHistoryResponse)
def get_order_history_favorites(
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> FavoritesHistoryResponse:
    user, _ = auth
    return preference_service.get_favorites_summary(db, user)


@router.get("/api/orders/history/{order_id}", response_model=HistoricalOrderDetail)
def get_order_history_detail(
    order_id: uuid.UUID,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> HistoricalOrderDetail:
    user, _ = auth
    return preference_service.get_completed_order_detail(db, user, order_id)
