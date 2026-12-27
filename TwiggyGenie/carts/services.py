"""Shared cart service layer with deterministic safety guardrails."""

from decimal import Decimal

from django.db import IntegrityError, transaction

from accounts.constants import normalize_allergens
from accounts.models import UserProfile
from commerce.errors import CommerceError
from commerce.eta import calculate_eta_minutes, haversine_km, resolve_user_location
from commerce.policy import (
    effective_blocked_allergens,
    effective_diet,
    is_dish_allergen_safe,
    is_dish_diet_allowed,
)
from restaurants.models import Dish
from .models import Cart, CartItem

MAX_ITEM_QUANTITY = 50
MAX_TOTAL_UNITS = 100
HIGH_VALUE_THRESHOLD_INR = Decimal('2000.00')


def _lock_profile_and_cart(user) -> tuple[UserProfile, Cart]:
    """
    Consistent lock order: profile -> cart (PostgreSQL row locking).
    Note: SQLite does not enforce SELECT ... FOR UPDATE row locks.
    """
    profile, _ = UserProfile.objects.select_for_update().get_or_create(user=user)
    cart = Cart.objects.select_for_update().filter(user=user, status=Cart.STATUS_ACTIVE).first()
    if cart is None:
        try:
            cart = Cart.objects.create(user=user, status=Cart.STATUS_ACTIVE)
        except IntegrityError:
            cart = Cart.objects.select_for_update().get(user=user, status=Cart.STATUS_ACTIVE)
    return profile, cart


def get_active_cart(user) -> Cart:
    """Safely retrieve or create the authenticated user's active cart."""
    cart = Cart.objects.filter(user=user, status=Cart.STATUS_ACTIVE).first()
    if cart is not None:
        return cart
    try:
        return Cart.objects.create(user=user, status=Cart.STATUS_ACTIVE)
    except IntegrityError:
        return Cart.objects.get(user=user, status=Cart.STATUS_ACTIVE)


def _check_version(cart: Cart, expected_cart_version: int | None) -> None:
    if expected_cart_version is not None and cart.version != int(expected_cart_version):
        raise CommerceError(
            'CART_VERSION_CONFLICT',
            f'Cart version mismatch: expected {expected_cart_version}, actual {cart.version}.',
            {'expected_version': expected_cart_version, 'actual_version': cart.version},
            http_status=409,
        )


def _effective_budget(profile: UserProfile, cart: Cart, requested_max_total: Decimal | None = None) -> Decimal:
    """
    Order-specific budget overrides profile default when explicitly set:
        effective_budget = order_budget if order_budget is not None else profile_budget
    An optional requested_max_total can only narrow the effective budget further.
    """
    base = (
        Decimal(str(cart.effective_budget))
        if cart.effective_budget is not None
        else Decimal(str(profile.default_budget))
    )
    if requested_max_total is None:
        return base
    cap = Decimal(str(requested_max_total))
    if cap <= 0 or not cap.is_finite():
        raise CommerceError('INVALID_INPUT', 'max_total must be a positive finite number.', http_status=400)
    return min(base, cap)


def _effective_max_eta(cart: Cart, requested_max_eta: int | None = None) -> int | None:
    candidates = []
    if cart.max_eta_minutes is not None:
        candidates.append(int(cart.max_eta_minutes))
    if requested_max_eta is not None:
        eta = int(requested_max_eta)
        if eta <= 0:
            raise CommerceError('INVALID_INPUT', 'max_eta_minutes must be positive.', http_status=400)
        candidates.append(eta)
    return min(candidates) if candidates else None


def _get_dish_or_404(dish_id: str) -> Dish:
    try:
        return Dish.objects.select_related('restaurant').get(pk=dish_id)
    except Dish.DoesNotExist as exc:
        raise CommerceError(
            'NOT_FOUND',
            f'Dish "{dish_id}" was not found.',
            {'dish_id': dish_id},
            http_status=404,
        ) from exc


def _validate_quantity(quantity: int, allow_zero: bool = False) -> int:
    try:
        qty = int(quantity)
    except (TypeError, ValueError) as exc:
        raise CommerceError('INVALID_INPUT', 'Quantity must be an integer.', http_status=400) from exc
    min_qty = 0 if allow_zero else 1
    if qty < min_qty or qty > MAX_ITEM_QUANTITY:
        raise CommerceError(
            'INVALID_INPUT',
            f'Quantity must be between {min_qty} and {MAX_ITEM_QUANTITY}.',
            {'quantity': qty},
            http_status=400,
        )
    return qty


def _validate_dish_policy(
    profile: UserProfile,
    cart: Cart,
    dish: Dish,
    *,
    extra_allergens: list[str] | None = None,
    requested_diet: str | None = None,
    max_eta_minutes: int | None = None,
) -> int:
    """Validate a single dish against city, open status, diet, allergens, and ETA."""
    if dish.restaurant.city != profile.city:
        raise CommerceError(
            'CITY_MISMATCH',
            f'Dish "{dish.id}" is in {dish.restaurant.city}, not your delivery city {profile.city}.',
            {'dish_city': dish.restaurant.city, 'profile_city': profile.city},
            http_status=409,
        )
    if not dish.restaurant.is_open:
        raise CommerceError(
            'RESTAURANT_CLOSED',
            f'Restaurant "{dish.restaurant.name}" is currently closed.',
            {'restaurant_id': dish.restaurant_id},
            http_status=409,
        )

    req_diet = effective_diet(cart.requested_diet or profile.diet, requested_diet)
    if not is_dish_diet_allowed(dish, profile.diet, req_diet):
        raise CommerceError(
            'DIET_CONFLICT',
            f'Dish "{dish.name}" violates your {profile.diet} dietary preference.',
            {'dish_id': dish.id, 'veg_type': dish.veg_type, 'jain_friendly': dish.jain_friendly},
            http_status=409,
        )

    blocked = effective_blocked_allergens(
        profile.allergens,
        list(cart.extra_excluded_allergens or []) + list(extra_allergens or []),
    )
    if not is_dish_allergen_safe(dish, blocked):
        raise CommerceError(
            'ALLERGEN_CONFLICT',
            f'Dish "{dish.name}" conflicts with your allergen restrictions.',
            {'dish_id': dish.id, 'blocked_allergens': sorted(blocked)},
            http_status=409,
        )

    user_lat, user_lng, _ = resolve_user_location(profile)
    distance_km = haversine_km(user_lat, user_lng, dish.restaurant.lat, dish.restaurant.lng)
    eta = calculate_eta_minutes(dish.prep_minutes, distance_km)
    eff_eta = _effective_max_eta(cart, max_eta_minutes)
    if eff_eta is not None and eta > eff_eta:
        raise CommerceError(
            'ETA_EXCEEDED',
            f'Dish "{dish.name}" estimated ETA ({eta} min) exceeds limit ({eff_eta} min).',
            {'eta_minutes': eta, 'max_eta_minutes': eff_eta},
            http_status=409,
        )
    return eta


def _serialize_cart(profile: UserProfile, cart: Cart) -> dict:
    """Build canonical CartView dict with live DB prices, ETA, and safety violations."""
    items_qs = list(cart.items.select_related('dish__restaurant').order_by('dish_id'))
    user_lat, user_lng, _ = resolve_user_location(profile)
    eff_budget = _effective_budget(profile, cart)
    eff_eta = _effective_max_eta(cart)
    blocked = effective_blocked_allergens(profile.allergens, cart.extra_excluded_allergens)
    req_diet = cart.requested_diet

    lines: list[dict] = []
    subtotal = Decimal('0.00')
    violations: list[str] = []
    restaurant_ids: set[str] = set()
    max_prep = 0
    travel_minutes = 0
    restaurant_name = None

    for item in items_qs:
        dish = item.dish
        restaurant = dish.restaurant
        restaurant_ids.add(restaurant.id)
        restaurant_name = restaurant.name
        unit_price = Decimal(str(dish.price))
        line_total = unit_price * Decimal(item.quantity)
        subtotal += line_total

        distance_km = haversine_km(user_lat, user_lng, restaurant.lat, restaurant.lng)
        dish_eta = calculate_eta_minutes(dish.prep_minutes, distance_km)
        travel_minutes = max(travel_minutes, dish_eta - dish.prep_minutes)
        max_prep = max(max_prep, dish.prep_minutes)

        line_eligible = True
        if restaurant.city != profile.city:
            line_eligible = False
            violations.append(f'{dish.name}: city mismatch ({restaurant.city} != {profile.city}).')
        if not restaurant.is_open:
            line_eligible = False
            violations.append(f'{dish.name}: restaurant {restaurant.name} is closed.')
        if not is_dish_diet_allowed(dish, profile.diet, req_diet):
            line_eligible = False
            violations.append(f'{dish.name}: violates dietary preference ({profile.diet}).')
        if not is_dish_allergen_safe(dish, blocked):
            line_eligible = False
            violations.append(f'{dish.name}: conflicts with allergen restrictions.')

        lines.append({
            'dish_id': dish.id,
            'name': dish.name,
            'restaurant_id': restaurant.id,
            'quantity': item.quantity,
            'unit_price': float(unit_price),
            'line_total': float(line_total),
            'veg_type': dish.veg_type,
            'jain_friendly': dish.jain_friendly,
            'allergens': list(dish.allergens) if isinstance(dish.allergens, list) else [],
            'spice_level': dish.spice_level,
            'eta_minutes': dish_eta,
            'eligible': line_eligible,
        })

    if len(restaurant_ids) > 1:
        violations.append('Cart contains dishes from multiple restaurants.')

    cart_eta = (max_prep + travel_minutes) if items_qs else None
    if eff_eta is not None and cart_eta is not None and cart_eta > eff_eta:
        violations.append(f'Cart ETA ({cart_eta} min) exceeds max ETA ({eff_eta} min).')

    fees = Decimal('0.00')
    total = subtotal + fees
    remaining = eff_budget - total
    if total > eff_budget:
        violations.append(f'Cart total (₹{total}) exceeds effective budget (₹{eff_budget}).')

    warnings: list[str] = []
    if total > HIGH_VALUE_THRESHOLD_INR:
        warnings.append(f'High-value order: total ₹{total} exceeds ₹{HIGH_VALUE_THRESHOLD_INR}.')

    return {
        'cart_id': str(cart.id),
        'cart_version': cart.version,
        'restaurant_id': next(iter(restaurant_ids)) if len(restaurant_ids) == 1 else None,
        'restaurant_name': restaurant_name if len(restaurant_ids) == 1 else None,
        'items': lines,
        'subtotal': float(subtotal),
        'fees': float(fees),
        'total': float(total),
        'currency': cart.currency,
        'profile_budget': float(profile.default_budget),
        'order_budget': float(cart.effective_budget) if cart.effective_budget is not None else None,
        'effective_budget': float(eff_budget),
        'budget_remaining': float(remaining),
        'eta_minutes': cart_eta,
        'eta_is_estimated': True,
        'eligible': len(violations) == 0,
        'violations': violations,
        'warnings': warnings,
    }


def view_cart(user) -> dict:
    profile, _ = UserProfile.objects.get_or_create(user=user)
    cart = get_active_cart(user)
    return _serialize_cart(profile, cart)


def _persist_stricter_constraints(
    cart: Cart,
    profile: UserProfile,
    *,
    max_total: Decimal | None = None,
    max_eta_minutes: int | None = None,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
) -> None:
    if max_total is not None:
        cart.effective_budget = _effective_budget(profile, cart, max_total)
    if max_eta_minutes is not None:
        cart.max_eta_minutes = _effective_max_eta(cart, max_eta_minutes)
    if exclude_allergens:
        try:
            merged = sorted(
                set(normalize_allergens(cart.extra_excluded_allergens or []))
                | set(normalize_allergens(exclude_allergens))
            )
        except ValueError as exc:
            raise CommerceError('INVALID_INPUT', str(exc), http_status=400) from exc
        cart.extra_excluded_allergens = merged
    if diet:
        cart.requested_diet = effective_diet(cart.requested_diet or profile.diet, diet)


def _check_proposed_cart_totals(
    profile: UserProfile,
    cart: Cart,
    items_map: dict[str, tuple[Dish, int]],
    *,
    requested_max_total: Decimal | None = None,
) -> None:
    total_units = sum(qty for _, qty in items_map.values())
    if total_units > MAX_TOTAL_UNITS:
        raise CommerceError(
            'INVALID_INPUT',
            f'Total cart units ({total_units}) exceed maximum allowed ({MAX_TOTAL_UNITS}).',
            {'total_units': total_units, 'max_total_units': MAX_TOTAL_UNITS},
            http_status=400,
        )
    subtotal = sum((Decimal(str(dish.price)) * Decimal(qty) for dish, qty in items_map.values()), Decimal('0.00'))
    eff_budget = _effective_budget(profile, cart, requested_max_total)
    if subtotal > eff_budget:
        details = {
            'proposed_total': float(subtotal),
            'effective_budget': float(eff_budget),
        }
        if subtotal > HIGH_VALUE_THRESHOLD_INR:
            details['high_value_warning'] = True
        raise CommerceError(
            'BUDGET_EXCEEDED',
            f'Proposed cart total (₹{subtotal}) exceeds effective budget (₹{eff_budget}).',
            details,
            http_status=409,
        )


def add_to_cart(
    user,
    dish_id: str,
    quantity: int = 1,
    *,
    max_total: Decimal | None = None,
    max_eta_minutes: int | None = None,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
    expected_cart_version: int | None = None,
) -> dict:
    qty_to_add = _validate_quantity(quantity)
    dish = _get_dish_or_404(dish_id)

    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)

        _validate_dish_policy(
            profile, cart, dish,
            extra_allergens=exclude_allergens,
            requested_diet=diet,
            max_eta_minutes=max_eta_minutes,
        )

        existing_items = list(cart.items.select_related('dish__restaurant'))
        for item in existing_items:
            if item.dish.restaurant_id != dish.restaurant_id:
                raise CommerceError(
                    'RESTAURANT_CONFLICT',
                    f'Cart already contains dishes from another restaurant ({item.dish.restaurant.name}). Clear cart before switching.',
                    {'current_restaurant_id': item.dish.restaurant_id, 'requested_restaurant_id': dish.restaurant_id},
                    http_status=409,
                )

        items_map = {item.dish_id: (item.dish, item.quantity) for item in existing_items}
        current_qty = items_map[dish.id][1] if dish.id in items_map else 0
        new_qty = current_qty + qty_to_add
        if new_qty > MAX_ITEM_QUANTITY:
            raise CommerceError(
                'INVALID_INPUT',
                f'Quantity for "{dish.name}" cannot exceed {MAX_ITEM_QUANTITY}.',
                {'dish_id': dish.id, 'proposed_quantity': new_qty},
                http_status=400,
            )
        items_map[dish.id] = (dish, new_qty)
        _check_proposed_cart_totals(profile, cart, items_map, requested_max_total=max_total)

        _persist_stricter_constraints(
            cart, profile,
            max_total=max_total,
            max_eta_minutes=max_eta_minutes,
            exclude_allergens=exclude_allergens,
            diet=diet,
        )
        CartItem.objects.update_or_create(cart=cart, dish=dish, defaults={'quantity': new_qty})
        cart.version += 1
        cart.save()

    return _serialize_cart(profile, cart)


def update_cart_item(user, dish_id: str, quantity: int, *, expected_cart_version: int | None = None) -> dict:
    new_qty = _validate_quantity(quantity, allow_zero=True)
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)

        item = cart.items.select_related('dish__restaurant').filter(dish_id=dish_id).first()
        if item is None:
            raise CommerceError('NOT_FOUND', f'Dish "{dish_id}" is not in your cart.', http_status=404)

        if new_qty == 0:
            item.delete()
        else:
            _validate_dish_policy(profile, cart, item.dish)
            existing_items = list(cart.items.select_related('dish__restaurant'))
            items_map = {it.dish_id: (it.dish, it.quantity) for it in existing_items}
            items_map[dish_id] = (item.dish, new_qty)
            _check_proposed_cart_totals(profile, cart, items_map)
            item.quantity = new_qty
            item.save(update_fields=['quantity'])

        cart.version += 1
        cart.save(update_fields=['version', 'updated_at'])

    return _serialize_cart(profile, cart)


def remove_from_cart(user, dish_id: str, *, expected_cart_version: int | None = None) -> dict:
    """Remove an item from the cart — allowed even if the item is now unsafe."""
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)

        deleted, _ = cart.items.filter(dish_id=dish_id).delete()
        if deleted == 0:
            raise CommerceError('NOT_FOUND', f'Dish "{dish_id}" is not in your cart.', http_status=404)

        cart.version += 1
        cart.save(update_fields=['version', 'updated_at'])

    return _serialize_cart(profile, cart)


def swap_cart_item(
    user,
    old_dish_id: str,
    new_dish_id: str,
    *,
    quantity: int | None = None,
    expected_cart_version: int | None = None,
) -> dict:
    new_dish = _get_dish_or_404(new_dish_id)
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)

        old_item = cart.items.select_related('dish__restaurant').filter(dish_id=old_dish_id).first()
        if old_item is None:
            raise CommerceError('NOT_FOUND', f'Dish "{old_dish_id}" is not in your cart.', http_status=404)

        target_qty = _validate_quantity(old_item.quantity if quantity is None else quantity)
        _validate_dish_policy(profile, cart, new_dish)

        other_items = [it for it in cart.items.select_related('dish__restaurant') if it.dish_id != old_dish_id]
        for it in other_items:
            if it.dish.restaurant_id != new_dish.restaurant_id:
                raise CommerceError(
                    'RESTAURANT_CONFLICT',
                    f'Replacement dish belongs to a different restaurant ({new_dish.restaurant.name}).',
                    http_status=409,
                )

        items_map = {it.dish_id: (it.dish, it.quantity) for it in other_items}
        existing_new_qty = items_map[new_dish.id][1] if new_dish.id in items_map else 0
        final_qty = existing_new_qty + target_qty if new_dish.id != old_dish_id else target_qty
        if final_qty > MAX_ITEM_QUANTITY:
            raise CommerceError('INVALID_INPUT', f'Quantity cannot exceed {MAX_ITEM_QUANTITY}.', http_status=400)
        items_map[new_dish.id] = (new_dish, final_qty)
        _check_proposed_cart_totals(profile, cart, items_map)

        if old_dish_id != new_dish_id:
            old_item.delete()
        CartItem.objects.update_or_create(cart=cart, dish=new_dish, defaults={'quantity': final_qty})
        cart.version += 1
        cart.save(update_fields=['version', 'updated_at'])

    return _serialize_cart(profile, cart)


def clear_cart(user, *, expected_cart_version: int | None = None) -> dict:
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)
        cart.items.all().delete()
        cart.effective_budget = None
        cart.max_eta_minutes = None
        cart.extra_excluded_allergens = []
        cart.requested_diet = None
        cart.version += 1
        cart.save()

    return _serialize_cart(profile, cart)


def set_order_budget(
    user,
    order_budget: Decimal | None,
    *,
    expected_cart_version: int | None = None,
) -> dict:
    """
    Explicitly set or reset (None) the active cart's order-specific budget.
    Never modifies the user's saved profile budget.
    """
    new_budget: Decimal | None = None
    if order_budget is not None:
        try:
            new_budget = Decimal(str(order_budget))
        except Exception as exc:
            raise CommerceError('INVALID_INPUT', 'order_budget must be a valid decimal number.', http_status=400) from exc
        if not new_budget.is_finite() or new_budget <= 0:
            raise CommerceError('INVALID_INPUT', 'order_budget must be a positive finite number.', http_status=400)

    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)

        items = list(cart.items.select_related('dish'))
        cart_total = sum((Decimal(str(it.dish.price)) * Decimal(it.quantity) for it in items), Decimal('0.00'))
        target_effective = new_budget if new_budget is not None else Decimal(str(profile.default_budget))

        if target_effective < cart_total:
            raise CommerceError(
                'BUDGET_EXCEEDED',
                f'Budget (₹{target_effective}) cannot be lower than current cart total (₹{cart_total}).',
                {'cart_total': float(cart_total), 'requested_budget': float(target_effective)},
                http_status=409,
            )

        cart.effective_budget = new_budget
        cart.version += 1
        cart.save(update_fields=['effective_budget', 'version', 'updated_at'])

    return {
        'profile_budget': float(profile.default_budget),
        'order_budget': float(new_budget) if new_budget is not None else None,
        'effective_budget': float(target_effective),
        'cart_total': float(cart_total),
        'budget_remaining': float(target_effective - cart_total),
        'cart_version': cart.version,
    }


def tighten_cart_constraints(
    user,
    *,
    max_total: Decimal | None = None,
    max_eta_minutes: int | None = None,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
    expected_cart_version: int | None = None,
) -> dict:
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        _check_version(cart, expected_cart_version)
        _persist_stricter_constraints(
            cart, profile,
            max_total=max_total,
            max_eta_minutes=max_eta_minutes,
            exclude_allergens=exclude_allergens,
            diet=diet,
        )
        cart.version += 1
        cart.save()

    return _serialize_cart(profile, cart)
