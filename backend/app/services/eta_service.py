"""Deterministic Haversine ETA calculation service (Stage 1 ETA_AND_SEARCH_DESIGN.md)."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0
ROAD_DETOUR_FACTOR = 1.30
URBAN_SPEED_KMH = 22.0
MIN_TRAVEL_MINUTES = 5.0


def haversine_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def calculate_eta(
    rest_lat: float,
    rest_lng: float,
    user_lat: float,
    user_lng: float,
    prep_minutes: int,
) -> tuple[int, float, int]:
    """Return (eta_minutes, road_distance_km, travel_minutes)."""
    straight_km = haversine_distance_km(rest_lat, rest_lng, user_lat, user_lng)
    road_km = straight_km * ROAD_DETOUR_FACTOR
    travel_minutes = math.ceil(max(MIN_TRAVEL_MINUTES, (road_km / URBAN_SPEED_KMH) * 60.0))
    return prep_minutes + travel_minutes, round(road_km, 2), travel_minutes
