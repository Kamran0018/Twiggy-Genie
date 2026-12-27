from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import UserProfile
from carts.models import Cart, CartItem
from restaurants.models import Dish, Restaurant

User = get_user_model()


class CartAndGuardrailsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='buyer',
            email='buyer@example.com',
            password='StrongPassword123!',
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            city='Bengaluru',
            diet='veg',
            allergens=['peanut'],
            default_budget=Decimal('500.00'),
        )
        self.token = str(AccessToken.for_user(self.user))

        self.other = User.objects.create_user(
            username='other',
            email='other@example.com',
            password='StrongPassword123!',
        )
        UserProfile.objects.create(
            user=self.other,
            city='Bengaluru',
            diet='nonveg',
            allergens=[],
            default_budget=Decimal('1000.00'),
        )
        self.other_token = str(AccessToken.for_user(self.other))

        self.r1 = Restaurant.objects.create(
            id='R001', name='Kitchen One', city='Bengaluru', cuisine='North Indian',
            description='Safe', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.50'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        self.r2 = Restaurant.objects.create(
            id='R002', name='Kitchen Two', city='Bengaluru', cuisine='Biryani',
            description='Second', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.20'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        self.r_closed = Restaurant.objects.create(
            id='R003', name='Closed Place', city='Bengaluru', cuisine='Biryani',
            description='Closed', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.00'), open_hours='10:00-22:00', is_open=False, price_band=2,
        )

        self.d_veg = Dish.objects.create(
            id='D0001', restaurant=self.r1, name='Veg Pulao', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('200.00'), prep_minutes=15, rating=Decimal('4.50'),
        )
        self.d_veg2 = Dish.objects.create(
            id='D0002', restaurant=self.r1, name='Dal Fry', veg_type='veg',
            jain_friendly=False, spice_level=3, allergens=[],
            price=Decimal('180.00'), prep_minutes=25, rating=Decimal('4.40'),
        )
        self.d_peanut = Dish.objects.create(
            id='D0003', restaurant=self.r1, name='Peanut Poha', veg_type='veg',
            jain_friendly=False, spice_level=2, allergens=['peanut'],
            price=Decimal('120.00'), prep_minutes=10, rating=Decimal('4.10'),
        )
        self.d_chicken = Dish.objects.create(
            id='D0004', restaurant=self.r1, name='Chicken Tikka', veg_type='nonveg',
            jain_friendly=False, spice_level=4, allergens=[],
            price=Decimal('250.00'), prep_minutes=20, rating=Decimal('4.60'),
        )
        self.d_r2 = Dish.objects.create(
            id='D0005', restaurant=self.r2, name='R2 Veg Rice', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('150.00'), prep_minutes=12, rating=Decimal('4.20'),
        )
        self.d_closed = Dish.objects.create(
            id='D0006', restaurant=self.r_closed, name='Closed Dish', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('100.00'), prep_minutes=10, rating=Decimal('4.00'),
        )

    def _auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token or self.token}')

    def test_one_active_cart_per_user_constraint(self):
        Cart.objects.create(user=self.user, status=Cart.STATUS_ACTIVE)
        with self.assertRaises(IntegrityError):
            Cart.objects.create(user=self.user, status=Cart.STATUS_ACTIVE)

    def test_unauthorized_cart_access_rejected(self):
        res = self.client.get(reverse('api_cart'))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_add_update_remove_clear_and_parallel_eta(self):
        self._auth()
        r1 = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001', 'quantity': 1}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertEqual(r1.data['total'], 200.0)
        self.assertEqual(r1.data['eta_minutes'], 15)

        # Adding another dish uses max(prep_minutes) = 25, not sum 40
        r2 = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0002', 'quantity': 1}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertEqual(r2.data['total'], 380.0)
        self.assertEqual(r2.data['eta_minutes'], 25)

        # Quantity 0 removes item
        r3 = self.client.patch(reverse('api_cart_item_detail', args=['D0002']), {'quantity': 0}, format='json')
        self.assertEqual(r3.status_code, status.HTTP_200_OK)
        self.assertEqual(len(r3.data['items']), 1)

        # Clear cart
        r4 = self.client.delete(reverse('api_cart'))
        self.assertEqual(r4.status_code, status.HTTP_200_OK)
        self.assertEqual(r4.data['items'], [])

    def test_diet_allergen_closed_and_restaurant_conflict_rejected(self):
        self._auth()
        res_diet = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0004'}, format='json')
        self.assertEqual(res_diet.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res_diet.data['code'], 'DIET_CONFLICT')

        res_alg = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0003'}, format='json')
        self.assertEqual(res_alg.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res_alg.data['code'], 'ALLERGEN_CONFLICT')

        res_closed = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0006'}, format='json')
        self.assertEqual(res_closed.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res_closed.data['code'], 'RESTAURANT_CLOSED')

        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001'}, format='json')
        res_conflict = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0005'}, format='json')
        self.assertEqual(res_conflict.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res_conflict.data['code'], 'RESTAURANT_CONFLICT')

    def test_repeated_add_budget_bypass_blocked(self):
        self._auth()
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001', 'quantity': 2}, format='json')
        res = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001', 'quantity': 1}, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data['code'], 'BUDGET_EXCEEDED')
        self.assertEqual(CartItem.objects.get(dish=self.d_veg).quantity, 2)

    def test_atomic_swap_and_failed_swap_preserves_original(self):
        self._auth()
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001', 'quantity': 1}, format='json')
        # Failed swap (peanut dish) keeps original item
        bad = self.client.post(
            reverse('api_cart_swap'),
            {'old_dish_id': 'D0001', 'new_dish_id': 'D0003'},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(CartItem.objects.filter(dish_id='D0001').exists())

        # Valid swap replaces atomically
        good = self.client.post(
            reverse('api_cart_swap'),
            {'old_dish_id': 'D0001', 'new_dish_id': 'D0002'},
            format='json',
        )
        self.assertEqual(good.status_code, status.HTTP_200_OK)
        self.assertEqual([i['dish_id'] for i in good.data['items']], ['D0002'])

    def test_stale_cart_version_conflict(self):
        self._auth()
        r1 = self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001'}, format='json')
        stale_version = r1.data['cart_version'] - 1
        r2 = self.client.post(
            reverse('api_cart_items'),
            {'dish_id': 'D0002', 'expected_cart_version': stale_version},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(r2.data['code'], 'CART_VERSION_CONFLICT')

    def test_unsafe_item_can_still_be_removed_after_profile_change(self):
        self._auth()
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0002'}, format='json')
        # Change profile to jain -> D0002 (non-jain) becomes unsafe
        self.profile.diet = 'jain'
        self.profile.save(update_fields=['diet'])

        view = self.client.get(reverse('api_cart'))
        self.assertFalse(view.data['eligible'])
        self.assertTrue(len(view.data['violations']) > 0)

        rem = self.client.delete(reverse('api_cart_item_detail', args=['D0002']))
        self.assertEqual(rem.status_code, status.HTTP_200_OK)
        self.assertEqual(rem.data['items'], [])

    def test_per_user_cart_isolation(self):
        self._auth(self.token)
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001'}, format='json')
        self._auth(self.other_token)
        other_cart = self.client.get(reverse('api_cart'))
        self.assertEqual(other_cart.data['items'], [])
