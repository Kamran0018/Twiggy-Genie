from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import UserProfile
from carts.services import add_to_cart, set_order_budget, view_cart
from commerce.errors import CommerceError
from orders.models import Order, OrderConfirmation, OrderStatusEvent
from orders.services import advance_order_statuses, place_order, preview_order
from restaurants.models import Dish, Restaurant

User = get_user_model()


class OrderLifecycleAndConfirmationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='orderuser', email='order@example.com', password='StrongPassword123!'
        )
        self.profile = UserProfile.objects.create(
            user=self.user, city='Bengaluru', diet='veg', allergens=[], default_budget=Decimal('500.00')
        )
        self.token = str(AccessToken.for_user(self.user))

        self.other = User.objects.create_user(
            username='otheruser', email='other2@example.com', password='StrongPassword123!'
        )
        UserProfile.objects.create(
            user=self.other, city='Bengaluru', diet='veg', allergens=[], default_budget=Decimal('500.00')
        )
        self.other_token = str(AccessToken.for_user(self.other))

        self.r1 = Restaurant.objects.create(
            id='R001', name='Order Kitchen', city='Bengaluru', cuisine='North Indian',
            description='Safe', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.50'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        self.d1 = Dish.objects.create(
            id='D0001', restaurant=self.r1, name='Veg Thali', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('250.00'), prep_minutes=15, rating=Decimal('4.50'),
        )
        self.d_expensive = Dish.objects.create(
            id='D0002', restaurant=self.r1, name='Mega Feast', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('1000.00'), prep_minutes=20, rating=Decimal('4.60'),
        )

    def _auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token or self.token}')

    def test_empty_cart_preview_rejected(self):
        self._auth()
        res = self.client.post(reverse('api_order_preview'))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data['code'], 'EMPTY_CART')

    def test_preview_place_snapshot_conversion_and_reset_budget(self):
        self._auth()
        add_to_cart(self.user, 'D0001', 1)
        set_order_budget(self.user, Decimal('800.00'))

        preview = self.client.post(reverse('api_order_preview'))
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(Order.objects.count(), 0)
        token = preview.data['confirmation_id']
        self.assertIsNotNone(token)
        # Raw token is NOT stored in DB
        self.assertFalse(OrderConfirmation.objects.filter(token_hash=token).exists())

        placed = self.client.post(reverse('api_order_place'), {'confirmation_id': token}, format='json')
        self.assertEqual(placed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(placed.data['status'], 'PLACED')
        self.assertEqual(placed.data['total'], 250.0)

        # Duplicate placement rejected
        dup = self.client.post(reverse('api_order_place'), {'confirmation_id': token}, format='json')
        self.assertEqual(dup.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(dup.data['code'], 'CONFIRMATION_ALREADY_USED')
        self.assertEqual(Order.objects.count(), 1)

        # Changing dish price does not alter historical order snapshot
        self.d1.price = Decimal('999.00')
        self.d1.save(update_fields=['price'])
        fetched = self.client.get(reverse('api_order_detail', args=[placed.data['order_id']]))
        self.assertEqual(fetched.data['items'][0]['unit_price'], 250.0)

        # New cart resets to profile default budget (500), not previous 800
        new_cart = view_cart(self.user)
        self.assertIsNone(new_cart['order_budget'])
        self.assertEqual(new_cart['effective_budget'], 500.0)

    def test_expired_and_cross_user_and_stale_confirmations(self):
        add_to_cart(self.user, 'D0001', 1)
        now = timezone.now()
        p = preview_order(self.user, now=now)
        token = p['confirmation_id']

        # Cross-user rejected
        with self.assertRaises(CommerceError) as ctx:
            place_order(self.other, token, now=now)
        self.assertEqual(ctx.exception.code, 'INVALID_CONFIRMATION')

        # Expired rejected
        with self.assertRaises(CommerceError) as ctx:
            place_order(self.user, token, now=now + timedelta(minutes=6))
        self.assertEqual(ctx.exception.code, 'CONFIRMATION_EXPIRED')

        # Cart modification invalidates confirmation
        add_to_cart(self.user, 'D0001', 1)
        with self.assertRaises(CommerceError) as ctx:
            place_order(self.user, token, now=now)
        self.assertEqual(ctx.exception.code, 'CART_CHANGED')

    def test_high_value_exact_2000_vs_above_2000(self):
        self._auth()
        set_order_budget(self.user, Decimal('3000.00'))
        add_to_cart(self.user, 'D0002', 2)  # Exactly 2000 -> normal preview
        p2000 = self.client.post(reverse('api_order_preview'))
        self.assertFalse(p2000.data['requires_high_value_confirmation'])
        self.assertIsNotNone(p2000.data['confirmation_id'])

        # Add 250 -> 2250 > 2000 -> high-value challenge required
        add_to_cart(self.user, 'D0001', 1)
        phv = self.client.post(reverse('api_order_preview'))
        self.assertTrue(phv.data['requires_high_value_confirmation'])
        self.assertIsNone(phv.data['confirmation_id'])
        challenge_id = phv.data['high_value_confirmation_id']

        # Challenge token cannot directly place order
        bad_place = self.client.post(reverse('api_order_place'), {'confirmation_id': challenge_id}, format='json')
        self.assertEqual(bad_place.status_code, status.HTTP_400_BAD_REQUEST)

        # Acknowledge high-value -> issues final confirmation token
        ack = self.client.post(
            reverse('api_order_high_value'),
            {'high_value_confirmation_id': challenge_id},
            format='json',
        )
        self.assertEqual(ack.status_code, status.HTTP_200_OK)
        self.assertTrue(ack.data['high_value_approved'])
        final_token = ack.data['confirmation_id']

        placed = self.client.post(reverse('api_order_place'), {'confirmation_id': final_token}, format='json')
        self.assertEqual(placed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(placed.data['total'], 2250.0)

    def test_simulator_idempotency_and_cancellation_rules(self):
        self._auth()
        add_to_cart(self.user, 'D0001', 1)
        t0 = timezone.now()
        p = preview_order(self.user, now=t0)
        order_data = place_order(self.user, p['confirmation_id'], now=t0)
        order = Order.objects.get(pk=order_data['order_id'])

        # Advance to ACCEPTED (+12s) — idempotent on repeat
        advance_order_statuses(now=order.created_at + timedelta(seconds=12))
        advance_order_statuses(now=order.created_at + timedelta(seconds=12))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.STATUS_ACCEPTED)
        self.assertEqual(OrderStatusEvent.objects.filter(order=order, new_status='ACCEPTED').count(), 1)

        # Cancel allowed in ACCEPTED
        c_res = self.client.post(reverse('api_order_cancel', args=[order.id]), {'reason': 'Changed mind'}, format='json')
        self.assertEqual(c_res.status_code, status.HTTP_200_OK)
        self.assertEqual(c_res.data['status'], 'CANCELLED')

        # Cancelled order never advances
        advance_order_statuses(now=order.created_at + timedelta(seconds=120))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.STATUS_CANCELLED)

        # Cross-user order access rejected
        self._auth(self.other_token)
        iso = self.client.get(reverse('api_order_detail', args=[order.id]))
        self.assertEqual(iso.status_code, status.HTTP_404_NOT_FOUND)

    def test_track_and_cancel_by_order_reference_and_invalid_id(self):
        from commerce.errors import CommerceError
        from orders.services import cancel_order, track_order

        add_to_cart(self.user, 'D0001', 1)
        p = preview_order(self.user)
        order_data = place_order(self.user, p['confirmation_id'])
        ref = order_data['order_reference']

        # Track using human-readable order_reference (case-insensitive)
        tracked = track_order(self.user, ref.lower())
        self.assertEqual(tracked['order_reference'], ref)

        # Cross-user lookup by reference rejected with ORDER_NOT_FOUND
        with self.assertRaises(CommerceError) as ctx_other:
            cancel_order(self.other, ref)
        self.assertEqual(ctx_other.exception.code, 'ORDER_NOT_FOUND')

        # Invalid malformed string raises CommerceError ORDER_NOT_FOUND (not ValidationError)
        with self.assertRaises(CommerceError) as ctx_bad:
            cancel_order(self.user, 'NOT-A-VALID-ORDER')
        self.assertEqual(ctx_bad.exception.code, 'ORDER_NOT_FOUND')

        # Cancel using human-readable order_reference succeeds cleanly
        cancelled = cancel_order(self.user, ref, reason='User requested')
        self.assertEqual(cancelled['status'], 'CANCELLED')
