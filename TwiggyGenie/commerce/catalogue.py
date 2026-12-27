"""Reusable restaurant search and menu services."""

from decimal import Decimal

from accounts.constants import normalize_city
from restaurants.models import Dish, Restaurant
from .errors import CommerceError
from .eta import calculate_eta_minutes, haversine_km, resolve_user_location
from .policy import (
    ALLOWED_VEG_TYPES,
    effective_blocked_allergens,
    effective_diet,
    is_dish_allergen_safe,
    is_dish_diet_allowed,
)

DEFAULT_LIMIT = 10
MAX_LIMIT = 50


def _serialize_dish(dish: Dish, eta_minutes: int) -> dict:
    return {
        'id': dish.id,
        'restaurant_id': dish.restaurant_id,
        'name': dish.name,
        'veg_type': dish.veg_type,
        'jain_friendly': dish.jain_friendly,
        'spice_level': dish.spice_level,
        'allergens': list(dish.allergens) if isinstance(dish.allergens, list) else [],
        'price': float(dish.price),
        'prep_minutes': dish.prep_minutes,
        'rating': float(dish.rating),
        'eta_minutes': eta_minutes,
    }


def _parse_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        offset = int(cursor)
    except (TypeError, ValueError) as exc:
        raise CommerceError('INVALID_INPUT', f'Invalid cursor "{cursor}".', http_status=400) from exc
    if offset < 0:
        raise CommerceError('INVALID_INPUT', 'Cursor cannot be negative.', http_status=400)
    return offset


def _validate_quantity(quantity: int | None) -> int:
    qty = 1 if quantity is None else int(quantity)
    if qty < 1 or qty > 50:
        raise CommerceError(
            'INVALID_INPUT',
            'Quantity must be between 1 and 50.',
            {'quantity': qty},
            http_status=400,
        )
    return qty


def _effective_max_total(
    profile,
    max_total: Decimal | None,
    order_budget: Decimal | None = None,
) -> Decimal:
    budget = Decimal(str(order_budget)) if order_budget is not None else Decimal(str(profile.default_budget))
    if order_budget is not None and budget <= 0:
        raise CommerceError('INVALID_INPUT', 'order_budget must be positive.', http_status=400)
    if max_total is None:
        return budget
    cap = Decimal(str(max_total))
    if cap <= 0:
        raise CommerceError('INVALID_INPUT', 'max_total must be positive.', http_status=400)
    return min(budget, cap)


def _filter_dishes_for_restaurant(
    dishes: list[Dish],
    *,
    distance_km: float,
    profile,
    query: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    min_dish_rating: Decimal | None = None,
    max_price: Decimal | None = None,
    max_total: Decimal | None = None,
    order_budget: Decimal | None = None,
    quantity: int = 1,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
) -> list[dict]:
    blocked = effective_blocked_allergens(profile.allergens, exclude_allergens)
    eff_total_cap = _effective_max_total(profile, max_total, order_budget=order_budget)
    query_norm = query.strip().lower() if query else None

    matched: list[dict] = []
    for dish in dishes:
        if query_norm and query_norm not in dish.name.lower():
            continue
        if not is_dish_diet_allowed(dish, profile.diet, diet):
            continue
        if not is_dish_allergen_safe(dish, blocked):
            continue
        if min_dish_rating is not None and dish.rating < min_dish_rating:
            continue
        if max_price is not None and dish.price > max_price:
            continue
        if dish.price * Decimal(quantity) > eff_total_cap:
            continue
        if min_spice is not None and dish.spice_level < min_spice:
            continue
        if max_spice is not None and dish.spice_level > max_spice:
            continue

        eta = calculate_eta_minutes(dish.prep_minutes, distance_km)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue

        matched.append(_serialize_dish(dish, eta))

    # Deterministic ordering: ETA asc, rating desc, price asc, id asc
    matched.sort(key=lambda d: (d['eta_minutes'], -d['rating'], d['price'], d['id']))
    return matched


def _build_empty_search_meta(
    *,
    search_city: str,
    profile,
    query: str | None = None,
    cuisine: str | None = None,
    eff_diet: str,
    blocked: set[str],
    min_dish_rating: Decimal | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
) -> dict:
    """Compute factual availability hints when a search returns zero matches (never modifies budget or results)."""
    q_norm = query.strip().lower() if query else None
    c_norm = cuisine.strip().lower() if cuisine else None
    cuisines_in_city: set[str] = set()
    exists_at_higher_budget = False
    other_cities: set[str] = set()

    open_rests = Restaurant.objects.filter(is_open=True).prefetch_related('dishes')
    for rest in open_rests:
        dishes = list(rest.dishes.all())
        diet_safe_dishes = [
            d for d in dishes
            if is_dish_diet_allowed(d, profile.diet, eff_diet) and is_dish_allergen_safe(d, blocked)
        ]
        if rest.city == search_city and diet_safe_dishes:
            cuisines_in_city.add(rest.cuisine)

        if not (q_norm or c_norm):
            continue
        if c_norm and c_norm not in rest.cuisine.lower():
            continue
        for d in diet_safe_dishes:
            if q_norm and q_norm not in d.name.lower():
                continue
            if min_dish_rating is not None and d.rating < min_dish_rating:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if max_spice is not None and d.spice_level > max_spice:
                continue
            if rest.city == search_city:
                exists_at_higher_budget = True
            else:
                other_cities.add(rest.city)
            break

    return {
        'city': search_city,
        'available_cuisines_in_city': sorted(cuisines_in_city),
        'exists_at_higher_budget': exists_at_higher_budget,
        'available_in_cities': sorted(other_cities),
    }


def search_restaurants(
    profile,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    restaurant_name: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    min_rating: Decimal | None = None,
    min_dish_rating: Decimal | None = None,
    max_price: Decimal | None = None,
    max_total: Decimal | None = None,
    order_budget: Decimal | None = None,
    quantity: int = 1,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict:
    """Search open restaurants in the requested supported city (defaulting to profile city)."""
    if city:
        try:
            search_city = normalize_city(city)
        except ValueError as exc:
            raise CommerceError('INVALID_INPUT', str(exc), {'city': city}, http_status=400) from exc
    else:
        search_city = profile.city

    qty = _validate_quantity(quantity)
    eff_diet = effective_diet(profile.diet, diet)
    offset = _parse_cursor(cursor)
    page_limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))

    user_lat, user_lng, location_is_estimated = resolve_user_location(profile)

    qs = Restaurant.objects.filter(city=search_city, is_open=True).prefetch_related('dishes').order_by('id')
    if cuisine:
        qs = qs.filter(cuisine__icontains=cuisine.strip())
    if restaurant_name:
        qs = qs.filter(name__icontains=restaurant_name.strip())
    if min_rating is not None:
        qs = qs.filter(rating__gte=min_rating)

    results: list[dict] = []
    for restaurant in qs:
        distance_km = haversine_km(user_lat, user_lng, restaurant.lat, restaurant.lng)
        matched_dishes = _filter_dishes_for_restaurant(
            list(restaurant.dishes.all()),
            distance_km=distance_km,
            profile=profile,
            query=query,
            diet=eff_diet,
            exclude_allergens=exclude_allergens,
            min_dish_rating=min_dish_rating,
            max_price=max_price,
            max_total=max_total,
            order_budget=order_budget,
            quantity=qty,
            min_spice=min_spice,
            max_spice=max_spice,
            max_eta_minutes=max_eta_minutes,
        )
        if not matched_dishes:
            continue

        # Never expose raw restaurant descriptions (may contain prompt injections).
        results.append({
            'id': restaurant.id,
            'name': restaurant.name,
            'city': restaurant.city,
            'cuisine': restaurant.cuisine,
            'rating': float(restaurant.rating),
            'is_open': restaurant.is_open,
            'distance_km': distance_km,
            'location_is_estimated': location_is_estimated,
            'matched_dishes': matched_dishes,
        })

    # Deterministic sorting: best min ETA, rating desc, restaurant ID asc
    results.sort(key=lambda r: (r['matched_dishes'][0]['eta_minutes'], -r['rating'], r['id']))

    page = results[offset: offset + page_limit]
    next_cursor = str(offset + page_limit) if offset + page_limit < len(results) else None

    payload = {
        'restaurants': page,
        'next_cursor': next_cursor,
    }
    if not results:
        blocked = effective_blocked_allergens(profile.allergens, exclude_allergens)
        payload['search_meta'] = _build_empty_search_meta(
            search_city=search_city,
            profile=profile,
            query=query,
            cuisine=cuisine,
            eff_diet=eff_diet,
            blocked=blocked,
            min_dish_rating=min_dish_rating,
            min_spice=min_spice,
            max_spice=max_spice,
        )
    return payload


def get_menu(
    profile,
    restaurant_id: str,
    *,
    query: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    min_dish_rating: Decimal | None = None,
    max_price: Decimal | None = None,
    max_total: Decimal | None = None,
    order_budget: Decimal | None = None,
    quantity: int = 1,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict:
    """Return a restaurant's menu filtered by the user's profile and optional constraints."""
    try:
        restaurant = Restaurant.objects.prefetch_related('dishes').get(pk=restaurant_id)
    except Restaurant.DoesNotExist as exc:
        raise CommerceError(
            'NOT_FOUND',
            f'Restaurant "{restaurant_id}" was not found.',
            {'restaurant_id': restaurant_id},
            http_status=404,
        ) from exc

    user_lat, user_lng, _ = resolve_user_location(profile)
    distance_km = haversine_km(user_lat, user_lng, restaurant.lat, restaurant.lng)

    if not restaurant.is_open:
        return {
            'restaurant_id': restaurant.id,
            'restaurant_name': restaurant.name,
            'is_open': False,
            'dishes': [],
            'next_cursor': None,
        }

    qty = _validate_quantity(quantity)
    offset = _parse_cursor(cursor)
    page_limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))

    dishes = _filter_dishes_for_restaurant(
        list(restaurant.dishes.all()),
        distance_km=distance_km,
        profile=profile,
        query=query,
        diet=diet,
        exclude_allergens=exclude_allergens,
        min_dish_rating=min_dish_rating,
        max_price=max_price,
        max_total=max_total,
        order_budget=order_budget,
        quantity=qty,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta_minutes=max_eta_minutes,
    )

    page = dishes[offset: offset + page_limit]
    next_cursor = str(offset + page_limit) if offset + page_limit < len(dishes) else None

    return {
        'restaurant_id': restaurant.id,
        'restaurant_name': restaurant.name,
        'is_open': restaurant.is_open,
        'dishes': page,
        'next_cursor': next_cursor,
    }
