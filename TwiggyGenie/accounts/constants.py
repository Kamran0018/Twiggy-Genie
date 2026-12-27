"""Domain constants and validation helpers for user accounts and preferences."""

from decimal import Decimal

DIET_CHOICES = [
    ('veg', 'Vegetarian'),
    ('nonveg', 'Non-Vegetarian'),
    ('jain', 'Jain'),
    ('eggetarian', 'Eggetarian'),
]
VALID_DIETS = {choice[0] for choice in DIET_CHOICES}

CITY_CHOICES = [
    ('Bengaluru', 'Bengaluru'),
    ('Chennai', 'Chennai'),
    ('Delhi', 'Delhi'),
    ('Hyderabad', 'Hyderabad'),
    ('Mumbai', 'Mumbai'),
    ('Pune', 'Pune'),
]
VALID_CITIES = {choice[0] for choice in CITY_CHOICES}
CITY_LOOKUP = {city.lower(): city for city in VALID_CITIES}

VALID_ALLERGENS = {
    'dairy',
    'egg',
    'gluten',
    'peanut',
    'shellfish',
    'soy',
    'tree_nut',
}

ALLERGEN_ALIASES = {
    'peanuts': 'peanut',
    'groundnut': 'peanut',
    'groundnuts': 'peanut',
    'peanut': 'peanut',
    'tree_nuts': 'tree_nut',
    'tree nuts': 'tree_nut',
    'treenut': 'tree_nut',
    'treenuts': 'tree_nut',
    'nuts': 'tree_nut',
    'tree_nut': 'tree_nut',
    'milk': 'dairy',
    'lactose': 'dairy',
    'dairy': 'dairy',
    'eggs': 'egg',
    'egg': 'egg',
    'wheat': 'gluten',
    'gluten': 'gluten',
    'soya': 'soy',
    'soybean': 'soy',
    'soy': 'soy',
    'shellfish': 'shellfish',
    'prawns': 'shellfish',
    'shrimp': 'shellfish',
}

DEFAULT_CITY_COORDS = {
    'Bengaluru': (Decimal('12.971600'), Decimal('77.594600')),
    'Mumbai': (Decimal('19.076000'), Decimal('72.877700')),
    'Delhi': (Decimal('28.613900'), Decimal('77.209000')),
    'Hyderabad': (Decimal('17.385000'), Decimal('78.486700')),
    'Chennai': (Decimal('13.082700'), Decimal('80.270700')),
    'Pune': (Decimal('18.520400'), Decimal('73.856700')),
}


def normalize_city(value: str) -> str:
    """Validate and return canonical city name."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError('City is required.')
    canonical = CITY_LOOKUP.get(value.strip().lower())
    if not canonical:
        allowed = ', '.join(sorted(VALID_CITIES))
        raise ValueError(f'Unsupported city "{value}". Allowed cities: {allowed}.')
    return canonical


def normalize_diet(value: str) -> str:
    """Validate and return canonical diet string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Diet is required.')
    normalized = value.strip().lower()
    if normalized not in VALID_DIETS:
        allowed = ', '.join(sorted(VALID_DIETS))
        raise ValueError(f'Invalid diet "{value}". Allowed values: {allowed}.')
    return normalized


def normalize_allergens(values) -> list[str]:
    """Validate and normalize a list of allergen names."""
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError('Allergens must be a list of allergen names.')

    normalized: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, str) or not item.strip():
            raise ValueError('Each allergen must be a non-empty string.')
        key = item.strip().lower().replace('-', '_')
        canonical = ALLERGEN_ALIASES.get(key)
        if not canonical or canonical not in VALID_ALLERGENS:
            allowed = ', '.join(sorted(VALID_ALLERGENS))
            raise ValueError(f'Unknown allergen "{item}". Allowed values: {allowed}.')
        if canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized
