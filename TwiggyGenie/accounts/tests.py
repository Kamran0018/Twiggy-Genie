from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from .models import UserProfile

User = get_user_model()


class SessionAuthTests(TestCase):
    def test_homepage_renders(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Welcome to Twiggy Genie')

    def test_signup_creates_user_and_profile(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'alice',
                'email': 'alice@example.com',
                'city': 'Delhi',
                'diet': 'veg',
                'default_budget': '450.00',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
        )
        self.assertRedirects(response, reverse('profile'))
        user = User.objects.get(username='alice')
        self.assertEqual(user.email, 'alice@example.com')
        self.assertEqual(user.profile.city, 'Delhi')
        self.assertEqual(user.profile.diet, 'veg')
        self.assertEqual(user.profile.default_budget, Decimal('450.00'))

    def test_login_and_logout(self):
        User.objects.create_user(username='bob', email='bob@example.com', password='StrongPass123!')
        # Incorrect password
        bad = self.client.post(reverse('login'), {'username': 'bob', 'password': 'wrong'})
        self.assertEqual(bad.status_code, 200)
        # Valid login
        good = self.client.post(reverse('login'), {'username': 'bob', 'password': 'StrongPass123!'})
        self.assertRedirects(good, reverse('profile'))
        # Logout via POST
        out = self.client.post(reverse('logout'))
        self.assertRedirects(out, reverse('home'))
        # Profile protected after logout
        prof = self.client.get(reverse('profile'))
        self.assertEqual(prof.status_code, 302)

    def test_profile_edit_requires_login_and_updates(self):
        user = User.objects.create_user(username='cara', email='cara@example.com', password='StrongPass123!')
        UserProfile.objects.create(user=user, city='Mumbai', diet='veg', default_budget=Decimal('300.00'))
        self.client.force_login(user)
        response = self.client.post(
            reverse('profile_edit'),
            {
                'phone_number': '9999999999',
                'address': '12 MG Road',
                'city': 'Pune',
                'diet': 'jain',
                'allergens': ['peanut', 'dairy'],
                'default_budget': '600.00',
            },
        )
        self.assertRedirects(response, reverse('profile'))
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.city, 'Pune')
        self.assertEqual(user.profile.diet, 'jain')
        self.assertEqual(user.profile.allergens, ['peanut', 'dairy'])
        self.assertEqual(user.profile.default_budget, Decimal('600.00'))


class AuthAndProfileAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _register(self, username='dev', email='dev@example.com', password='StrongPass123!', **extra):
        payload = {
            'username': username,
            'email': email,
            'password': password,
            'city': 'Bengaluru',
            'diet': 'eggetarian',
            'allergens': ['peanuts'],
            'default_budget': '500.00',
        }
        payload.update(extra)
        return self.client.post(reverse('api_register'), payload, format='json')

    def test_successful_registration_and_jwt_tokens(self):
        res = self._register()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertNotIn('password', res.data['user'])
        self.assertEqual(res.data['profile']['allergens'], ['peanut'])

    def test_invalid_registration(self):
        res = self._register(password='123', diet='keto')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', res.data)
        self.assertIn('diet', res.data)

    def test_duplicate_username(self):
        self._register(username='dupuser', email='dup1@example.com')
        res = self._register(username='dupuser', email='dup2@example.com')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', res.data)

    def test_jwt_login_and_refresh(self):
        self._register(username='eve', email='eve@example.com')
        bad = self.client.post(
            reverse('api_login'),
            {'username': 'eve', 'password': 'WrongPassword!'},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_401_UNAUTHORIZED)

        login_res = self.client.post(
            reverse('api_login'),
            {'username': 'eve', 'password': 'StrongPass123!'},
            format='json',
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertIn('access', login_res.data)
        self.assertIn('refresh', login_res.data)

        refresh_res = self.client.post(
            reverse('api_token_refresh'),
            {'refresh': login_res.data['refresh']},
            format='json',
        )
        self.assertEqual(refresh_res.status_code, status.HTTP_200_OK)
        self.assertIn('access', refresh_res.data)

    def test_unauthorized_profile_access_rejected(self):
        res = self.client.get(reverse('api_profile'))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_profile_access_and_update(self):
        reg = self._register(username='fay', email='fay@example.com')
        token = reg.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

        get_res = self.client.get(reverse('api_profile'))
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data['username'], 'fay')

        patch_res = self.client.patch(
            reverse('api_profile'),
            {'diet': 'nonveg', 'allergens': ['milk', 'tree nuts'], 'default_budget': '750.00'},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['diet'], 'nonveg')
        self.assertEqual(patch_res.data['allergens'], ['dairy', 'tree_nut'])
        self.assertEqual(patch_res.data['default_budget'], '750.00')

    def test_invalid_diet_budget_and_allergen(self):
        reg = self._register(username='gus', email='gus@example.com')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {reg.data['access']}")

        bad_diet = self.client.patch(reverse('api_profile'), {'diet': 'vegan'}, format='json')
        self.assertEqual(bad_diet.status_code, status.HTTP_400_BAD_REQUEST)

        bad_budget = self.client.patch(reverse('api_profile'), {'default_budget': '-10'}, format='json')
        self.assertEqual(bad_budget.status_code, status.HTTP_400_BAD_REQUEST)

        bad_allergen = self.client.patch(reverse('api_profile'), {'allergens': ['kryptonite']}, format='json')
        self.assertEqual(bad_allergen.status_code, status.HTTP_400_BAD_REQUEST)

    def test_per_user_profile_isolation(self):
        reg1 = self._register(username='u1', email='u1@example.com', city='Delhi')
        reg2 = self._register(username='u2', email='u2@example.com', city='Chennai')

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {reg1.data['access']}")
        r1 = self.client.get(reverse('api_profile'))
        self.assertEqual(r1.data['username'], 'u1')
        self.assertEqual(r1.data['city'], 'Delhi')

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {reg2.data['access']}")
        r2 = self.client.get(reverse('api_profile'))
        self.assertEqual(r2.data['username'], 'u2')
        self.assertEqual(r2.data['city'], 'Chennai')


class EvalTokenAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_eval_token_creates_fresh_user_and_authenticates(self):
        url = reverse('api_eval_token')
        self.assertEqual(url, '/api/eval/token')

        payload = {
            'diet': 'veg',
            'allergens': ['peanuts'],
            'city': 'Delhi',
            'budget': 500,
        }
        res1 = self.client.post(url, payload, format='json')
        res2 = self.client.post(url, payload, format='json')

        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertIn('token', res1.data)
        self.assertIn('token', res2.data)
        self.assertNotEqual(res1.data['token'], res2.data['token'])

        # Authenticate against profile endpoint using eval token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res1.data['token']}")
        p1 = self.client.get(reverse('api_profile'))
        self.assertEqual(p1.status_code, status.HTTP_200_OK)
        self.assertEqual(p1.data['diet'], 'veg')
        self.assertEqual(p1.data['allergens'], ['peanut'])
        self.assertEqual(p1.data['city'], 'Delhi')

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res2.data['token']}")
        p2 = self.client.get(reverse('api_profile'))
        self.assertEqual(p2.status_code, status.HTTP_200_OK)
        self.assertNotEqual(p1.data['username'], p2.data['username'])
