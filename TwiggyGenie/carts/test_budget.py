from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import UserProfile
from commerce.catalogue import search_restaurants
from restaurants.models import Dish, Restaurant

User = get_user_model()


class OrderBudgetPolicyTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='budgetuser', email='budget@example.com', password='StrongPassword123!'
        )
        self.profile = UserProfile.objects.create(
            user=self.user, city='Bengaluru', diet='veg', allergens=[], default_budget=Decimal('500.00')
        )
        self.token = str(AccessToken.for_user(self.user))
        self.r1 = Restaurant.objects.create(
            id='R001', name='Budget Kitchen', city='Bengaluru', cuisine='North Indian',
            description='Safe', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.50'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        self.d_350 = Dish.objects.create(
            id='D0001', restaurant=self.r1, name='Veg Thali', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('350.00'), prep_minutes=15, rating=Decimal('4.50'),
        )
        self.d_600 = Dish.objects.create(
            id='D0002', restaurant=self.r1, name='Royal Veg Feast', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=[],
            price=Decimal('600.00'), prep_minutes=20, rating=Decimal('4.60'),
        )

    def _auth(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.token}')

    def test_unauthorized_budget_rejected(self):
        res = self.client.patch(reverse('api_cart_budget'), {'order_budget': 800}, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_set_higher_order_budget_keeps_profile_unchanged(self):
        self._auth()
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001'}, format='json')
        res = self.client.patch(reverse('api_cart_budget'), {'order_budget': 800}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['profile_budget'], 500.0)
        self.assertEqual(res.data['order_budget'], 800.0)
        self.assertEqual(res.data['effective_budget'], 800.0)
        self.assertEqual(res.data['cart_total'], 350.0)
        self.assertEqual(res.data['budget_remaining'], 450.0)

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.default_budget, Decimal('500.00'))

    def test_invalid_budget_and_reduction_below_total_rejected(self):
        self._auth()
        self.client.post(reverse('api_cart_items'), {'dish_id': 'D0001'}, format='json')

        for bad in (0, -100, 'not-a-number'):
            r = self.client.patch(reverse('api_cart_budget'), {'order_budget': bad}, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

        too_low = self.client.patch(reverse('api_cart_budget'), {'order_budget': 200}, format='json')
        self.assertEqual(too_low.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(too_low.data['code'], 'BUDGET_EXCEEDED')

    def test_reset_to_default_budget(self):
        self._auth()
        r1 = self.client.patch(reverse('api_cart_budget'), {'order_budget': 800}, format='json')
        v1 = r1.data['cart_version']
        r2 = self.client.patch(reverse('api_cart_budget'), {'order_budget': None}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertIsNone(r2.data['order_budget'])
        self.assertEqual(r2.data['effective_budget'], 500.0)
        self.assertEqual(r2.data['cart_version'], v1 + 1)

    def test_catalogue_search_respects_explicit_order_budget(self):
        default_res = search_restaurants(self.profile)
        self.assertEqual([d['id'] for d in default_res['restaurants'][0]['matched_dishes']], ['D0001'])

        higher_res = search_restaurants(self.profile, order_budget=Decimal('700.00'))
        ids = {d['id'] for d in higher_res['restaurants'][0]['matched_dishes']}
        self.assertEqual(ids, {'D0001', 'D0002'})

        lower_res = search_restaurants(self.profile, order_budget=Decimal('200.00'))
        self.assertEqual(lower_res['restaurants'], [])
