"""User profile, address CRUD, ownership enforcement, and deterministic city fallback."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import CITY_CENTROIDS
from app.core.errors import AppError
from app.db.models import Address, User, UserProfile
from app.policy.authorization_policy import assert_address_owner
from app.schemas.profile import (
    AddressCreateRequest,
    AddressResponse,
    ProfileResponse,
    ProfileUpdateRequest,
    ResolvedLocation,
)


def resolve_user_location(db: Session, profile: UserProfile) -> ResolvedLocation:
    """Resolve user coordinates from default address, or deterministic city centroid fallback.

    Never invents a street address when default_address_id is NULL.
    """
    if profile.default_address_id is not None:
        addr = db.scalar(
            select(Address).where(
                Address.id == profile.default_address_id,
                Address.user_id == profile.user_id,
            )
        )
        if addr is not None:
            return ResolvedLocation(
                city=addr.city,
                lat=addr.lat,
                lng=addr.lng,
                location_source="user_coordinates",
            )

    if profile.city not in CITY_CENTROIDS:
        raise AppError("UNSUPPORTED_CITY", f"No coordinate fallback for city {profile.city!r}.", status_code=422)
    lat, lng = CITY_CENTROIDS[profile.city]
    return ResolvedLocation(
        city=profile.city,
        lat=lat,
        lng=lng,
        location_source="city_centroid_fallback",
    )


def build_profile_response(db: Session, user: User, profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_eval_user=user.is_eval_user,
        diet=profile.diet,
        allergens=list(profile.allergens),
        city=profile.city,
        budget_inr=profile.budget_inr,
        default_address_id=profile.default_address_id,
        resolved_location=resolve_user_location(db, profile),
    )


def get_user_profile(db: Session, user: User) -> ProfileResponse:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is None:
        raise AppError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)
    return build_profile_response(db, user, profile)


def update_user_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> ProfileResponse:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is None:
        raise AppError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)

    fields_set = payload.model_fields_set

    if "default_address_id" in fields_set:
        if payload.default_address_id is None:
            profile.default_address_id = None
        else:
            addr = db.scalar(select(Address).where(Address.id == payload.default_address_id))
            assert_address_owner(
                addr,
                user,
                message="default_address_id must reference an address owned by the authenticated user.",
            )
            assert addr is not None
            if "city" in fields_set and payload.city is not None and payload.city != addr.city:
                raise AppError(
                    "CITY_MISMATCH",
                    "Requested profile city conflicts with the selected default address city.",
                    status_code=422,
                    details={"profile_city": payload.city, "address_city": addr.city},
                )
            profile.default_address_id = addr.id
            # Keep active profile city synchronized with the newly selected default address.
            profile.city = addr.city

    if "diet" in fields_set and payload.diet is not None:
        profile.diet = payload.diet
    if "allergens" in fields_set and payload.allergens is not None:
        profile.allergens = list(payload.allergens)
    if "city" in fields_set and payload.city is not None:
        if "default_address_id" not in fields_set and profile.default_address_id is not None:
            current_addr = db.scalar(
                select(Address).where(
                    Address.id == profile.default_address_id,
                    Address.user_id == user.id,
                )
            )
            if current_addr is not None and current_addr.city != payload.city:
                raise AppError(
                    "CITY_MISMATCH",
                    "Cannot change profile city while default address belongs to another city. Clear or switch default_address_id first.",
                    status_code=422,
                    details={"requested_city": payload.city, "default_address_city": current_addr.city},
                )
        profile.city = payload.city
    if "budget_inr" in fields_set:
        profile.budget_inr = payload.budget_inr

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError("FORBIDDEN", "Invalid profile address ownership reference.", status_code=403) from exc

    db.refresh(profile)
    return build_profile_response(db, user, profile)


def list_addresses(db: Session, user: User) -> list[AddressResponse]:
    rows = db.scalars(
        select(Address).where(Address.user_id == user.id).order_by(Address.created_at.asc())
    ).all()
    return [
        AddressResponse(
            id=row.id,
            user_id=row.user_id,
            label=row.label,
            street_line=row.street_line,
            city=row.city,
            lat=row.lat,
            lng=row.lng,
            created_at=row.created_at,
        )
        for row in rows
    ]


def create_address(db: Session, user: User, payload: AddressCreateRequest) -> AddressResponse:
    addr = Address(
        user_id=user.id,
        label=payload.label,
        street_line=payload.street_line,
        city=payload.city,
        lat=payload.lat,
        lng=payload.lng,
    )
    db.add(addr)
    db.flush()

    if payload.set_default:
        profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
        if profile is not None:
            profile.default_address_id = addr.id
            # Keep active profile city synchronized with the new default address.
            profile.city = addr.city

    db.commit()
    db.refresh(addr)
    return AddressResponse(
        id=addr.id,
        user_id=addr.user_id,
        label=addr.label,
        street_line=addr.street_line,
        city=addr.city,
        lat=addr.lat,
        lng=addr.lng,
        created_at=addr.created_at,
    )


def delete_address(db: Session, user: User, address_id: uuid.UUID) -> None:
    addr = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user.id))
    if addr is None:
        raise AppError("ADDRESS_NOT_FOUND", "Address not found.", status_code=404)
    db.delete(addr)
    db.commit()
