"""Authenticated user profile and addresses CRUD endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.profile import (
    AddressCreateRequest,
    AddressResponse,
    ProfileResponse,
    ProfileUpdateRequest,
)
from app.services.profile_service import (
    create_address,
    delete_address,
    get_user_profile,
    list_addresses,
    update_user_profile,
)


router = APIRouter(prefix="/api", tags=["profile"])


@router.get("/profile", response_model=ProfileResponse)
def read_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return get_user_profile(db, current_user)


@router.patch("/profile", response_model=ProfileResponse)
def patch_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return update_user_profile(db, current_user, payload)


@router.get("/addresses", response_model=list[AddressResponse])
def read_addresses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AddressResponse]:
    return list_addresses(db, current_user)


@router.post("/addresses", response_model=AddressResponse, status_code=201)
def add_address(
    payload: AddressCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressResponse:
    return create_address(db, current_user, payload)


@router.delete("/addresses/{address_id}", status_code=204)
def remove_address(
    address_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    delete_address(db, current_user, address_id)
    return Response(status_code=204)
