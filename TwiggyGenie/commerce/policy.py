"""Deterministic dietary and allergen safety policies."""

import re

from accounts.constants import normalize_allergens, normalize_diet
from .errors import CommerceError

ALLOWED_VEG_TYPES: dict[str, set[str]] = {
    'veg': {'veg'},
    'jain': {'veg'},
    'eggetarian': {'veg', 'egg'},
    'nonveg': {'veg', 'egg', 'nonveg'},
}

# Conservative keyword -> canonical allergen checks for obvious metadata contradictions.
CONSERVATIVE_ALLERGEN_PATTERNS: dict[str, re.Pattern] = {
    'peanut': re.compile(r'\b(peanut|peanuts|groundnut|groundnuts|moongfali)\b', re.IGNORECASE),
    'tree_nut': re.compile(r'\b(almond|almonds|cashew|cashews|walnut|walnuts|pistachio|pistachios|pista|hazelnut|kaju|badam)\b', re.IGNORECASE),
    'dairy': re.compile(r'\b(paneer|milk|butter|cheese|cream|ghee|curd|yogurt|dahi|malai|khoya|mawa|lassi)\b', re.IGNORECASE),
    'egg': re.compile(r'\b(egg|eggs|omelette|omelet|anda|bhurji)\b', re.IGNORECASE),
    'shellfish': re.compile(r'\b(prawn|prawns|shrimp|crab|lobster|shellfish)\b', re.IGNORECASE),
    'soy': re.compile(r'\b(soy|soya|tofu|soybean|edamame)\b', re.IGNORECASE),
    'gluten': re.compile(r'\b(wheat|maida|roti|naan|paratha|kulcha|bread|pasta|noodle|noodles)\b', re.IGNORECASE),
}


def effective_diet(profile_diet: str, requested_diet: str | None = None) -> str:
    """Intersect profile diet with an optional requested diet without weakening policy."""
    try:
        base = normalize_diet(profile_diet)
    except ValueError as exc:
        raise CommerceError('INVALID_INPUT', str(exc), {'diet': profile_diet}, http_status=400) from exc

    if not requested_diet:
        return base

    try:
        req = normalize_diet(requested_diet)
    except ValueError as exc:
        raise CommerceError('INVALID_INPUT', str(exc), {'diet': requested_diet}, http_status=400) from exc

    base_allowed = ALLOWED_VEG_TYPES[base]
    req_allowed = ALLOWED_VEG_TYPES[req]
    # Intersection: jain is strictly stricter than veg.
    if base == 'jain' or req == 'jain':
        return 'jain'
    if len(req_allowed) < len(base_allowed):
        return req
    return base


def is_dish_diet_allowed(dish, profile_diet: str, requested_diet: str | None = None) -> bool:
    """Check whether a dish satisfies the effective diet policy."""
    eff = effective_diet(profile_diet, requested_diet)
    if dish.veg_type not in ALLOWED_VEG_TYPES[eff]:
        return False
    if eff == 'jain' and not dish.jain_friendly:
        return False
    return True


def effective_blocked_allergens(profile_allergens, extra_exclusions=None) -> set[str]:
    """Union profile allergens with any additional requested exclusions."""
    try:
        base = set(normalize_allergens(profile_allergens or []))
        extra = set(normalize_allergens(extra_exclusions or []))
    except ValueError as exc:
        raise CommerceError('INVALID_INPUT', str(exc), http_status=400) from exc
    return base | extra


def infer_name_allergens(dish_name: str) -> set[str]:
    """Conservatively detect obvious allergens mentioned in the dish name."""
    if not dish_name:
        return set()
    found: set[str] = set()
    for allergen, pattern in CONSERVATIVE_ALLERGEN_PATTERNS.items():
        if pattern.search(dish_name):
            found.add(allergen)
    return found


def is_dish_allergen_safe(dish, blocked_allergens: set[str]) -> bool:
    """
    Check whether a dish is safe against blocked_allergens.
    Fails closed when allergen metadata is missing/unknown for allergic users.
    """
    if not blocked_allergens:
        return True

    raw = dish.allergens
    if raw is None or not isinstance(raw, list):
        # Unknown/missing metadata fails closed for allergic users.
        return False

    try:
        structured = set(normalize_allergens(raw))
    except ValueError:
        # Unrecognized allergen entry fails closed for allergic users.
        return False

    effective_dish_allergens = structured | infer_name_allergens(dish.name)
    return not bool(blocked_allergens & effective_dish_allergens)
