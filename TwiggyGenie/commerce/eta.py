"""Deterministic Haversine distance and delivery ETA calculations."""

import math
from decimal import Decimal

from accounts.constants import DEFAULT_CITY_COORDS
from .errors import CommerceError

EARTH_RADIUS_KM = 6371.0
DELIVERY_SPEED_KMPH = 20.0


def validate_coordinates(lat, lng) -> tuple[float, float]:
    """Validate latitude (-90..90) and longitude (-180..180)."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError) as exc:
        raise CommerceError(
            'INVALID_INPUT',
            'Coordinates must be valid numbers.',
            {'lat': lat, 'lng': lng},
            http_status=400,
        ) from exc

    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        raise CommerceError(
            'INVALID_INPUT',
            'Coordinates are out of valid range.',
            {'lat': lat_f, 'lng': lng_f},
            http_status=400,
        )
    return lat_f, lng_f


def resolve_user_location(profile) -> tuple[Decimal, Decimal, bool]:
    """Return (lat, lng, is_estimated) using saved coordinates or city-center fallback."""
    if profile.latitude is not None and profile.longitude is not None:
        validate_coordinates(profile.latitude, profile.longitude)
        return profile.latitude, profile.longitude, False

    coords = DEFAULT_CITY_COORDS.get(profile.city)
    if coords is None:
        raise CommerceError(
            'INVALID_INPUT',
            f'No default coordinates configured for city "{profile.city}".',
            {'city': profile.city},
            http_status=400,
        )
    return coords[0], coords[1], True


def haversine_km(lat1, lng1, lat2, lng2) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    lat1_f, lng1_f = validate_coordinates(lat1, lng1)
    lat2_f, lng2_f = validate_coordinates(lat2, lng2)

    phi1 = math.radians(lat1_f)
    phi2 = math.radians(lat2_f)
    d_phi = math.radians(lat2_f - lat1_f)
    d_lambda = math.radians(lng2_f - lng1_f)

    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_KM * c, 2)


def calculate_travel_minutes(distance_km: float, speed_kmph: float = DELIVERY_SPEED_KMPH) -> int:
    """travel_minutes = ceil(distance_km / speed_kmph * 60)."""
    if distance_km < 0:
        raise CommerceError('INVALID_INPUT', 'Distance cannot be negative.', http_status=400)
    if speed_kmph <= 0:
        raise CommerceError('INVALID_INPUT', 'Speed must be positive.', http_status=400)
    return math.ceil((distance_km / speed_kmph) * 60.0)


def calculate_eta_minutes(prep_minutes: int, distance_km: float, speed_kmph: float = DELIVERY_SPEED_KMPH) -> int:
    """eta_minutes = prep_minutes + travel_minutes."""
    if prep_minutes < 0:
        raise CommerceError('INVALID_INPUT', 'Prep minutes cannot be negative.', http_status=400)
    return int(prep_minutes) + calculate_travel_minutes(distance_km, speed_kmph)
