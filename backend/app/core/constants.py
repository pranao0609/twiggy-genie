"""Domain enums and verified dataset-derived constants."""

from __future__ import annotations

from enum import Enum


class ProfileDiet(str, Enum):
    """User profile dietary enum (POST /api/eval/token & user_profiles.diet).

    Intentionally separate from DishVegType: profile uses 'eggetarian',
    whereas dataset dishes.veg_type uses 'egg'.
    """

    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class DishVegType(str, Enum):
    """Dataset dish veg_type enum (dishes.veg_type)."""

    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class OrderStatus(str, Enum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class ConfirmationStatus(str, Enum):
    PENDING = "PENDING"
    CONSUMED = "CONSUMED"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"
    SYSTEM = "system"


# Supported cities and exact geometric centroids computed directly from the
# 20 dataset restaurants in each city (data/extracted/twiggy_genie_v1/restaurants.json).
# Used ONLY as a deterministic fallback when a user (e.g., eval-token user)
# has no delivery address / coordinates. No street address is invented.
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.96801, 77.58710),
    "Chennai": (13.06893, 80.27467),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Mumbai": (19.05897, 72.87822),
    "Pune": (18.51159, 73.87447),
}

SUPPORTED_CITIES: frozenset[str] = frozenset(CITY_CENTROIDS.keys())
CITY_CANONICAL_MAP: dict[str, str] = {c.lower(): c for c in SUPPORTED_CITIES}


def normalize_city(city: str) -> str | None:
    """Return canonical supported city name, or None if unsupported."""
    return CITY_CANONICAL_MAP.get(city.strip().lower())
