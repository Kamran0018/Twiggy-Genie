"""Order confirmation, placement, tracking, cancellation, and simulator services."""

import hashlib
import json
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import UserProfile
from carts.models import Cart
from carts.services import _lock_profile_and_cart, _serialize_cart
from commerce.errors import CommerceError
from commerce.eta import resolve_user_location
from .models import Order, OrderConfirmation, OrderItem, OrderStatusEvent

CONFIRMATION_TTL_SECONDS = 300  # 5 minutes
HIGH_VALUE_THRESHOLD_INR = Decimal('2000.00')
CANCELLABLE_STATUSES = {Order.STATUS_PLACED, Order.STATUS_ACCEPTED}

SIMULATION_STAGES = [
    (Order.STATUS_ACCEPTED, 10, 'Order accepted by restaurant.'),
    (Order.STATUS_PREPARING, 25, 'Restaurant is preparing your food.'),
    (Order.STATUS_OUT_FOR_DELIVERY, 50, 'Order is out for delivery.'),
    (Order.STATUS_DELIVERED, 80, 'Order delivered. Enjoy your meal!'),
]


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def _profile_snapshot_hash(profile: UserProfile) -> str:
    payload = {
        'city': profile.city,
        'diet': profile.diet,
        'allergens': sorted(profile.allergens or []),
        'address': profile.address or '',
        'default_budget': str(profile.default_budget),
        'latitude': str(profile.latitude) if profile.latitude is not None else None,
        'longitude': str(profile.longitude) if profile.longitude is not None else None,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode('utf-8')).hexdigest()


def _order_snapshot_hash(cart_view: dict, profile_hash: str) -> str:
    payload = {
        'cart_id': cart_view['cart_id'],
        'cart_version': cart_view['cart_version'],
        'restaurant_id': cart_view['restaurant_id'],
        'total': str(Decimal(str(cart_view['total']))),
        'effective_budget': str(Decimal(str(cart_view['effective_budget']))),
        'eta_minutes': cart_view['eta_minutes'],
        'profile_hash': profile_hash,
        'items': [
            {
                'dish_id': item['dish_id'],
                'quantity': item['quantity'],
                'unit_price': str(Decimal(str(item['unit_price']))),
                'line_total': str(Decimal(str(item['line_total']))),
            }
            for item in cart_view['items']
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode('utf-8')).hexdigest()


def _validate_cart_for_checkout(profile: UserProfile, cart: Cart) -> dict:
    cart_view = _serialize_cart(profile, cart)
    if not cart_view['items']:
        raise CommerceError('EMPTY_CART', 'Your cart is empty.', http_status=400)
    if not cart_view['eligible']:
        raise CommerceError(
            'DIET_CONFLICT' if any('diet' in v.lower() for v in cart_view['violations'])
            else 'ALLERGEN_CONFLICT' if any('allergen' in v.lower() for v in cart_view['violations'])
            else 'RESTAURANT_CLOSED' if any('closed' in v.lower() for v in cart_view['violations'])
            else 'BUDGET_EXCEEDED' if any('budget' in v.lower() for v in cart_view['violations'])
            else 'INVALID_INPUT',
            'Cart is not eligible for checkout.',
            {'violations': cart_view['violations']},
            http_status=409,
        )
    return cart_view


def _serialize_order(order: Order) -> dict:
    items = [
        {
            'dish_id': it.dish_id_snapshot,
            'name': it.dish_name,
            'quantity': it.quantity,
            'unit_price': float(it.unit_price),
            'line_total': float(it.line_total),
            'veg_type': it.veg_type,
            'jain_friendly': it.jain_friendly,
            'allergens': list(it.allergens_snapshot or []),
        }
        for it in order.items.all().order_by('dish_id_snapshot')
    ]
    history = [
        {
            'previous_status': ev.previous_status,
            'status': ev.new_status,
            'message': ev.message,
            'at': ev.timestamp.isoformat(),
        }
        for ev in order.status_events.all().order_by('timestamp', 'id')
    ]
    return {
        'order_id': str(order.id),
        'order_reference': order.order_reference,
        'restaurant_id': order.restaurant_id,
        'restaurant_name': order.restaurant.name,
        'status': order.status,
        'items': items,
        'subtotal': float(order.subtotal),
        'fees': float(order.fees),
        'total': float(order.total),
        'currency': order.currency,
        'effective_budget': float(order.effective_budget_snapshot),
        'delivery_address': order.delivery_address,
        'delivery_city': order.delivery_city,
        'location_is_estimated': order.location_is_estimated,
        'eta_minutes': order.delivery_eta_minutes,
        'eta_is_estimated': True,
        'created_at': order.created_at.isoformat(),
        'updated_at': order.updated_at.isoformat(),
        'cancelled_at': order.cancelled_at.isoformat() if order.cancelled_at else None,
        'cancellation_reason': order.cancellation_reason,
        'can_cancel': order.status in CANCELLABLE_STATUSES,
        'status_history': history,
    }


def _issue_confirmation(
    user,
    cart: Cart,
    profile_hash: str,
    order_hash: str,
    *,
    token_type: str,
    high_value_approved: bool = False,
    now=None,
) -> tuple[str, OrderConfirmation]:
    ts = now or timezone.now()
    # Invalidate previous live confirmations of the same type for this cart.
    OrderConfirmation.objects.filter(
        cart=cart,
        token_type=token_type,
        consumed_at__isnull=True,
        invalidated_at__isnull=True,
    ).update(invalidated_at=ts)

    raw_token = secrets.token_urlsafe(32)
    confirmation = OrderConfirmation.objects.create(
        token_type=token_type,
        user=user,
        cart=cart,
        cart_version=cart.version,
        profile_snapshot_hash=profile_hash,
        order_snapshot_hash=order_hash,
        token_hash=_hash_token(raw_token),
        high_value_approved=high_value_approved,
        expires_at=ts + timedelta(seconds=CONFIRMATION_TTL_SECONDS),
    )
    return raw_token, confirmation


def preview_order(user, *, now=None) -> dict:
    """
    Validate cart and issue a short-lived single-use confirmation token.
    For totals strictly > INR 2000, returns HIGH_VALUE_CONFIRMATION_REQUIRED with a challenge token.
    """
    ts = now or timezone.now()
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        cart_view = _validate_cart_for_checkout(profile, cart)
        _, _, is_estimated = resolve_user_location(profile)
        profile_hash = _profile_snapshot_hash(profile)
        order_hash = _order_snapshot_hash(cart_view, profile_hash)
        total = Decimal(str(cart_view['total']))

        if total > HIGH_VALUE_THRESHOLD_INR:
            challenge_token, challenge = _issue_confirmation(
                user, cart, profile_hash, order_hash,
                token_type=OrderConfirmation.TYPE_HIGH_VALUE,
                high_value_approved=False,
                now=ts,
            )
            return {
                'code': 'HIGH_VALUE_CONFIRMATION_REQUIRED',
                'requires_high_value_confirmation': True,
                'high_value_confirmation_id': challenge_token,
                'confirmation_id': None,
                'expires_at': challenge.expires_at.isoformat(),
                'cart': cart_view,
                'delivery_address': profile.address,
                'delivery_city': profile.city,
                'location_is_estimated': is_estimated,
                'summary': f'Order total ₹{total} exceeds ₹{HIGH_VALUE_THRESHOLD_INR}. Explicit high-value confirmation required.',
            }

        raw_token, confirmation = _issue_confirmation(
            user, cart, profile_hash, order_hash,
            token_type=OrderConfirmation.TYPE_FINAL,
            high_value_approved=False,
            now=ts,
        )
        return {
            'requires_high_value_confirmation': False,
            'high_value_confirmation_id': None,
            'confirmation_id': raw_token,
            'expires_at': confirmation.expires_at.isoformat(),
            'cart': cart_view,
            'delivery_address': profile.address,
            'delivery_city': profile.city,
            'location_is_estimated': is_estimated,
            'summary': f'Ready to place order for ₹{total}. Please confirm to place.',
        }


def confirm_high_value(user, challenge_id: str, *, now=None) -> dict:
    """
    Validate and consume a high-value challenge token, returning a final preview confirmation_id.
    """
    if not challenge_id or not isinstance(challenge_id, str):
        raise CommerceError('INVALID_CONFIRMATION', 'High-value confirmation ID is required.', http_status=400)

    ts = now or timezone.now()
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        challenge = (
            OrderConfirmation.objects.select_for_update()
            .filter(token_hash=_hash_token(challenge_id), token_type=OrderConfirmation.TYPE_HIGH_VALUE)
            .first()
        )
        if challenge is None or challenge.user_id != user.id:
            raise CommerceError('INVALID_CONFIRMATION', 'Invalid high-value confirmation ID.', http_status=400)
        if challenge.consumed_at is not None:
            raise CommerceError('CONFIRMATION_ALREADY_USED', 'High-value challenge already used.', http_status=409)
        if challenge.invalidated_at is not None:
            raise CommerceError('INVALID_CONFIRMATION', 'High-value challenge has been invalidated.', http_status=409)
        if ts >= challenge.expires_at:
            raise CommerceError('CONFIRMATION_EXPIRED', 'High-value challenge has expired. Request a new preview.', http_status=409)

        cart_view = _validate_cart_for_checkout(profile, cart)
        profile_hash = _profile_snapshot_hash(profile)
        order_hash = _order_snapshot_hash(cart_view, profile_hash)

        if challenge.cart_id != cart.id or challenge.cart_version != cart.version:
            raise CommerceError('CART_CHANGED', 'Cart changed since preview. Request a new preview.', http_status=409)
        if challenge.profile_snapshot_hash != profile_hash:
            raise CommerceError('PROFILE_CHANGED', 'Profile changed since preview. Request a new preview.', http_status=409)
        if challenge.order_snapshot_hash != order_hash:
            raise CommerceError('CART_CHANGED', 'Order snapshot changed since preview. Request a new preview.', http_status=409)

        challenge.consumed_at = ts
        challenge.save(update_fields=['consumed_at'])

        raw_token, confirmation = _issue_confirmation(
            user, cart, profile_hash, order_hash,
            token_type=OrderConfirmation.TYPE_FINAL,
            high_value_approved=True,
            now=ts,
        )
        _, _, is_estimated = resolve_user_location(profile)
        return {
            'requires_high_value_confirmation': False,
            'high_value_approved': True,
            'confirmation_id': raw_token,
            'expires_at': confirmation.expires_at.isoformat(),
            'cart': cart_view,
            'delivery_address': profile.address,
            'delivery_city': profile.city,
            'location_is_estimated': is_estimated,
            'summary': f'High-value amount acknowledged. Confirm to place order for ₹{cart_view["total"]}.',
        }


def place_order(user, confirmation_id: str, *, now=None) -> dict:
    """Validate confirmation token, revalidate cart/prices, create Order atomically, and convert cart."""
    if not confirmation_id or not isinstance(confirmation_id, str):
        raise CommerceError('INVALID_CONFIRMATION', 'confirmation_id is required.', http_status=400)

    ts = now or timezone.now()
    with transaction.atomic():
        profile, cart = _lock_profile_and_cart(user)
        confirmation = (
            OrderConfirmation.objects.select_for_update()
            .filter(token_hash=_hash_token(confirmation_id), token_type=OrderConfirmation.TYPE_FINAL)
            .first()
        )
        if confirmation is None or confirmation.user_id != user.id:
            raise CommerceError('INVALID_CONFIRMATION', 'Invalid confirmation ID.', http_status=400)
        if confirmation.consumed_at is not None:
            raise CommerceError('CONFIRMATION_ALREADY_USED', 'Confirmation ID has already been used.', http_status=409)
        if confirmation.invalidated_at is not None:
            raise CommerceError('INVALID_CONFIRMATION', 'Confirmation ID has been invalidated.', http_status=409)
        if ts >= confirmation.expires_at:
            raise CommerceError('CONFIRMATION_EXPIRED', 'Confirmation ID has expired. Request a new preview.', http_status=409)

        cart_view = _validate_cart_for_checkout(profile, cart)
        profile_hash = _profile_snapshot_hash(profile)
        order_hash = _order_snapshot_hash(cart_view, profile_hash)

        if confirmation.cart_id != cart.id or confirmation.cart_version != cart.version:
            raise CommerceError('CART_CHANGED', 'Cart changed since preview. Request a new preview.', http_status=409)
        if confirmation.profile_snapshot_hash != profile_hash:
            raise CommerceError('PROFILE_CHANGED', 'Profile changed since preview. Request a new preview.', http_status=409)
        if confirmation.order_snapshot_hash != order_hash:
            raise CommerceError('CART_CHANGED', 'Order snapshot changed since preview. Request a new preview.', http_status=409)

        total = Decimal(str(cart_view['total']))
        if total > HIGH_VALUE_THRESHOLD_INR and not confirmation.high_value_approved:
            raise CommerceError(
                'HIGH_VALUE_CONFIRMATION_REQUIRED',
                f'Order total ₹{total} exceeds ₹{HIGH_VALUE_THRESHOLD_INR} and requires prior high-value confirmation.',
                http_status=409,
            )

        _, _, is_estimated = resolve_user_location(profile)
        order_ref = f'TG-{secrets.token_hex(4).upper()}'

        try:
            order = Order.objects.create(
                order_reference=order_ref,
                user=user,
                restaurant_id=cart_view['restaurant_id'],
                source_cart=cart,
                status=Order.STATUS_PLACED,
                subtotal=Decimal(str(cart_view['subtotal'])),
                fees=Decimal(str(cart_view['fees'])),
                total=total,
                currency=cart_view['currency'],
                effective_budget_snapshot=Decimal(str(cart_view['effective_budget'])),
                delivery_address=profile.address,
                delivery_city=profile.city,
                delivery_eta_minutes=cart_view['eta_minutes'] or 0,
                location_is_estimated=is_estimated,
                diet_snapshot=profile.diet,
                allergens_snapshot=list(profile.allergens or []),
            )
        except IntegrityError as exc:
            raise CommerceError('CONFIRMATION_ALREADY_USED', 'Order already placed for this cart.', http_status=409) from exc

        for line in cart_view['items']:
            OrderItem.objects.create(
                order=order,
                dish_id=line['dish_id'],
                dish_id_snapshot=line['dish_id'],
                dish_name=line['name'],
                unit_price=Decimal(str(line['unit_price'])),
                quantity=line['quantity'],
                line_total=Decimal(str(line['line_total'])),
                veg_type=line['veg_type'],
                jain_friendly=line['jain_friendly'],
                allergens_snapshot=line['allergens'],
            )

        OrderStatusEvent.objects.create(
            order=order,
            previous_status='',
            new_status=Order.STATUS_PLACED,
            message='Order placed successfully.',
        )

        confirmation.consumed_at = ts
        confirmation.save(update_fields=['consumed_at'])

        cart.status = Cart.STATUS_CONVERTED
        cart.save(update_fields=['status', 'updated_at'])

    return _serialize_order(order)


def list_orders(user, *, limit: int = 20, offset: int = 0) -> dict:
    qs = Order.objects.filter(user=user).select_related('restaurant').prefetch_related('items', 'status_events').order_by('-created_at', '-id')
    total = qs.count()
    page = qs[offset: offset + limit]
    return {
        'orders': [_serialize_order(o) for o in page],
        'total': total,
        'limit': limit,
        'offset': offset,
    }


def _resolve_user_order(queryset, user, order_id: str) -> Order:
    """Resolve an order strictly for `user` by UUID primary key OR human-readable order_reference."""
    raw = str(order_id or '').strip()
    if not raw:
        raise CommerceError('ORDER_NOT_FOUND', 'Order not found.', http_status=404)
    try:
        parsed_uuid = uuid.UUID(raw)
        return queryset.get(pk=parsed_uuid, user=user)
    except (ValueError, Order.DoesNotExist):
        pass
    try:
        return queryset.get(order_reference__iexact=raw, user=user)
    except (Order.DoesNotExist, ValueError, ValidationError) as exc:
        raise CommerceError('ORDER_NOT_FOUND', 'Order not found.', http_status=404) from exc


def _get_own_order_or_404(user, order_id: str) -> Order:
    qs = Order.objects.select_related('restaurant').prefetch_related('items', 'status_events')
    return _resolve_user_order(qs, user, order_id)


def get_order(user, order_id: str) -> dict:
    return _serialize_order(_get_own_order_or_404(user, order_id))


def track_order(user, order_id: str) -> dict:
    return _serialize_order(_get_own_order_or_404(user, order_id))


def cancel_order(user, order_id: str, reason: str = '', *, now=None) -> dict:
    ts = now or timezone.now()
    with transaction.atomic():
        qs = Order.objects.select_for_update().select_related('restaurant')
        order = _resolve_user_order(qs, user, order_id)

        if order.status not in CANCELLABLE_STATUSES:
            raise CommerceError(
                'CANCELLATION_NOT_ALLOWED',
                f'Order in status "{order.status}" cannot be cancelled.',
                {'status': order.status},
                http_status=409,
            )

        prev = order.status
        order.status = Order.STATUS_CANCELLED
        order.cancelled_at = ts
        order.cancellation_reason = (reason or '').strip()
        order.save(update_fields=['status', 'cancelled_at', 'cancellation_reason', 'updated_at'])

        OrderStatusEvent.objects.get_or_create(
            order=order,
            new_status=Order.STATUS_CANCELLED,
            defaults={
                'previous_status': prev,
                'message': order.cancellation_reason or 'Cancelled by user.',
            },
        )

    return _serialize_order(order)


def advance_order_statuses(*, now=None) -> int:
    """
    Advance eligible active orders based on elapsed time since creation.
    Safe to restart and idempotent (unique OrderStatusEvent per order+status).
    """
    ts = now or timezone.now()
    updated_count = 0
    active_orders = Order.objects.exclude(
        status__in=[Order.STATUS_DELIVERED, Order.STATUS_CANCELLED]
    )

    for order in active_orders:
        elapsed = (ts - order.created_at).total_seconds()
        with transaction.atomic():
            locked = Order.objects.select_for_update().get(pk=order.pk)
            if locked.status in (Order.STATUS_DELIVERED, Order.STATUS_CANCELLED):
                continue

            for target_status, offset_seconds, msg in SIMULATION_STAGES:
                if elapsed >= offset_seconds:
                    existing = OrderStatusEvent.objects.filter(
                        order=locked, new_status=target_status
                    ).exists()
                    if not existing:
                        prev = locked.status
                        locked.status = target_status
                        locked.save(update_fields=['status', 'updated_at'])
                        OrderStatusEvent.objects.create(
                            order=locked,
                            previous_status=prev,
                            new_status=target_status,
                            message=msg,
                        )
                        updated_count += 1
    return updated_count
