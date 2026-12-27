"""Real MCP & dataset integration tests for food-preference filtering (Scenarios A–F)."""

import json
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase

from accounts.models import UserProfile
from ai_agent.services import process_chat_message
from mcp_server.auth import reset_current_user, set_current_user
from mcp_server.tools import get_menu, search_restaurants
from restaurants.models import Dish, Restaurant

User = get_user_model()

DISCOVERED = [
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
    'update_cart_item', 'remove_from_cart', 'swap_cart_item',
    'clear_cart', 'set_order_budget', 'confirm_high_value', 'list_orders',
]


class FoodPreferenceFilteringTests(TransactionTestCase):
    def setUp(self):
        self.veg_user = User.objects.create_user(
            username='vegburgeruser', email='vegburger@example.com', password='StrongPassword123!'
        )
        UserProfile.objects.create(
            user=self.veg_user, city='Bengaluru', diet='veg', allergens=['peanut'], default_budget=Decimal('500.00'),
        )
        self.nonveg_user = User.objects.create_user(
            username='nvburgeruser', email='nvburger@example.com', password='StrongPassword123!'
        )
        UserProfile.objects.create(
            user=self.nonveg_user, city='Bengaluru', diet='nonveg', allergens=[], default_budget=Decimal('500.00'),
        )

        # Unrelated generic dishes (like the reported bug: Dabeli, Rasmalai, Chole Bhature)
        self.generic_rest = Restaurant.objects.create(
            id='R085', name='Sweet Corner 85', city='Bengaluru', cuisine='Street Food',
            description='Safe.', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.70'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        Dish.objects.create(
            id='D001', restaurant=self.generic_rest, name='Dabeli', veg_type='veg',
            jain_friendly=False, spice_level=2, allergens=[], price=Decimal('90.00'), prep_minutes=10, rating=Decimal('4.80'),
        )
        Dish.objects.create(
            id='D002', restaurant=self.generic_rest, name='Rasmalai', veg_type='veg',
            jain_friendly=True, spice_level=0, allergens=['dairy'], price=Decimal('120.00'), prep_minutes=10, rating=Decimal('4.90'),
        )
        Dish.objects.create(
            id='D003', restaurant=self.generic_rest, name='Chole Bhature', veg_type='veg',
            jain_friendly=False, spice_level=3, allergens=['gluten'], price=Decimal('160.00'), prep_minutes=15, rating=Decimal('4.70'),
        )

        # Restaurant with real veg burger, non-veg burger, expensive burger, peanut burger, and pizza
        self.bistro = Restaurant.objects.create(
            id='R901', name='Burger Craft', city='Bengaluru', cuisine='Street Food',
            description='Burgers and pizzas.', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.60'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        Dish.objects.create(
            id='DB01', restaurant=self.bistro, name='Crispy Veg Burger', veg_type='veg',
            jain_friendly=False, spice_level=2, allergens=['gluten'], price=Decimal('199.00'), prep_minutes=14, rating=Decimal('4.70'),
        )
        Dish.objects.create(
            id='DB02', restaurant=self.bistro, name='Classic Chicken Burger', veg_type='nonveg',
            jain_friendly=False, spice_level=2, allergens=['gluten'], price=Decimal('249.00'), prep_minutes=16, rating=Decimal('4.80'),
        )
        Dish.objects.create(
            id='DB03', restaurant=self.bistro, name='Truffle Veg Burger', veg_type='veg',
            jain_friendly=False, spice_level=1, allergens=['gluten'], price=Decimal('450.00'), prep_minutes=20, rating=Decimal('4.90'),
        )
        Dish.objects.create(
            id='DB04', restaurant=self.bistro, name='Peanut Satay Veg Burger', veg_type='veg',
            jain_friendly=False, spice_level=2, allergens=['peanut', 'gluten'], price=Decimal('210.00'), prep_minutes=15, rating=Decimal('4.90'),
        )
        Dish.objects.create(
            id='DP01', restaurant=self.bistro, name='Margherita Pizza', veg_type='veg',
            jain_friendly=True, spice_level=1, allergens=['dairy', 'gluten'], price=Decimal('280.00'), prep_minutes=18, rating=Decimal('4.80'),
        )
        self.calls: list[tuple[str, dict, dict]] = []

    def _make_real_mcp_caller(self, user):
        async def caller(tool_name, args):
            tool_map = {'search_restaurants': search_restaurants, 'get_menu': get_menu}
            ctx = set_current_user(user)
            try:
                res = await tool_map[tool_name](**args)
                self.calls.append((tool_name, dict(args), res))
                return res
            finally:
                reset_current_user(ctx)
        return caller

    def test_scenario_a_order_burger_300_i_want_burger_veg(self):
        caller = self._make_real_mcp_caller(self.veg_user)

        async def ask_diet_planner(msg, hist, tools):
            return {
                'intent': 'clarify',
                'tool_name': None,
                'clarification_question': 'Do you want a veg or non-veg burger?',
            }

        # Turn 1: "order burger for me" -> asks budget, stores requested_food='burger'
        t1 = process_chat_message(
            self.veg_user, 'order burger for me',
            tool_caller=caller, intent_planner=ask_diet_planner, discovered_tools=DISCOVERED,
        )
        cid = t1['conversation_id']
        self.assertEqual(t1['status'], 'clarification_needed')
        self.assertEqual(t1['response'], 'What budget do you have in mind?')
        self.assertEqual(t1['last_context']['requested_food'], 'burger')
        self.assertEqual(t1['last_context']['requested_cuisine'], 'burger')
        self.assertEqual(t1['last_context']['pending_question'], 'ask_budget')
        self.assertEqual(t1['last_context']['current_intent'], 'ORDER_FOOD')

        # Turn 2: "300" -> keeps query='burger', max_price=300, max_total=300, order_budget=300
        t2 = process_chat_message(
            self.veg_user, '300', conversation_id=cid,
            tool_caller=caller, intent_planner=ask_diet_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(t2['status'], 'completed')
        self.assertIn('Crispy Veg Burger', t2['response'])
        for unrelated in ('Dabeli', 'Rasmalai', 'Chole Bhature', 'Peanut Satay Veg Burger', 'Truffle Veg Burger', 'Classic Chicken Burger'):
            self.assertNotIn(unrelated, t2['response'])
        first_search_args = self.calls[0][1]
        self.assertEqual(first_search_args['query'], 'burger')
        self.assertEqual(first_search_args['max_price'], 300.0)
        self.assertEqual(first_search_args['max_total'], 300.0)
        self.assertEqual(first_search_args['order_budget'], 300.0)

        # Turn 3: "i want burger" -> planner asks veg vs non-veg; clears stale recs & sets pending_question='ask_diet'
        t3 = process_chat_message(
            self.veg_user, 'i want burger', conversation_id=cid,
            tool_caller=caller, intent_planner=ask_diet_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(t3['status'], 'clarification_needed')
        self.assertEqual(t3['last_context']['pending_question'], 'ask_diet')
        self.assertEqual(t3['last_context']['requested_food'], 'burger')
        self.assertEqual(t3['last_context']['active_budget'], 300.0)
        self.assertFalse(t3['last_context'].get('recommendations'))

        # Turn 4: "veg" -> resolves pending diet question, keeps burger + 300, calls real MCP with query='burger' & diet='veg'
        self.calls.clear()

        async def never_planner(msg, hist, tools):
            raise AssertionError('Planner must not be called when resolving pending ask_diet="veg"!')

        t4 = process_chat_message(
            self.veg_user, 'veg', conversation_id=cid,
            tool_caller=caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(t4['status'], 'completed')
        self.assertEqual(self.calls[0][0], 'search_restaurants')
        self.assertEqual(
            self.calls[0][1],
            {'diet': 'veg', 'query': 'burger', 'max_price': 300.0, 'max_total': 300.0, 'order_budget': 300.0},
        )
        # Follow-up get_menu also forwards query='burger' so Dabeli/Pizza are never merged!
        menu_call = [c for c in self.calls if c[0] == 'get_menu'][0]
        self.assertEqual(menu_call[1]['query'], 'burger')
        self.assertEqual(menu_call[1]['max_price'], 300.0)

        self.assertIn('Crispy Veg Burger', t4['response'])
        for unrelated in ('Dabeli', 'Rasmalai', 'Chole Bhature', 'Margherita Pizza', 'Classic Chicken Burger'):
            self.assertNotIn(unrelated, t4['response'])
        # UI cards and assistant text show exact same filtered dish IDs!
        card_ids = [d['id'] for d in t4['cards']['dishes']]
        self.assertEqual(card_ids, ['DB01'])

    def test_scenario_b_c_d_e_veg_nonveg_switch_pizza_and_anything(self):
        # B: Veg burger under ₹300
        veg_caller = self._make_real_mcp_caller(self.veg_user)

        async def never_planner(msg, hist, tools):
            raise AssertionError(f'Unexpected planner call for: {msg!r}')

        tb = process_chat_message(
            self.veg_user, 'Search for veg burger under ₹300.',
            tool_caller=veg_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(tb['status'], 'completed')
        self.assertEqual([d['id'] for d in tb['cards']['dishes']], ['DB01'])
        self.assertIn('Crispy Veg Burger', tb['response'])
        self.assertNotIn('Dabeli', tb['response'])

        # E: Ask for "anything" after a burger search -> picks matching burger, NEVER Dabeli!
        te = process_chat_message(
            self.veg_user, 'anything', conversation_id=tb['conversation_id'],
            tool_caller=veg_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(te['status'], 'awaiting_approval')
        self.assertEqual(te['pending_approval']['arguments']['dish_id'], 'DB01')
        self.assertIn('Crispy Veg Burger', te['response'])
        self.assertNotIn('Dabeli', te['response'])

        # D: Change burger to pizza mid-conversation -> clears burger recs, searches pizza within ₹300
        self.calls.clear()
        td = process_chat_message(
            self.veg_user, 'change burger to pizza', conversation_id=tb['conversation_id'],
            tool_caller=veg_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(td['status'], 'completed')
        self.assertEqual(self.calls[0][1]['query'], 'pizza')
        self.assertEqual(self.calls[0][1]['max_price'], 300.0)
        self.assertEqual([d['id'] for d in td['cards']['dishes']], ['DP01'])
        self.assertIn('Margherita Pizza', td['response'])
        self.assertNotIn('Crispy Veg Burger', td['response'])
        self.assertNotIn('Dabeli', td['response'])

        # C: Non-veg burger under ₹300 for veg user -> refused honestly without weakening profile diet
        tc_blocked = process_chat_message(
            self.veg_user, 'Search for non-veg burger under ₹300.',
            tool_caller=veg_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(tc_blocked['status'], 'completed')
        self.assertIsNone(tc_blocked['cards'])
        self.assertIn('cannot show non-veg', tc_blocked['response'].lower())

        # C: Non-veg burger under ₹300 for nonveg user -> strictly returns DB02 (NOT veg DB01!)
        self.calls.clear()
        nv_caller = self._make_real_mcp_caller(self.nonveg_user)
        tc_nv = process_chat_message(
            self.nonveg_user, 'Search for non-veg burger under ₹300.',
            tool_caller=nv_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(tc_nv['status'], 'completed')
        self.assertEqual(self.calls[0][1]['query'], 'burger')
        self.assertEqual(self.calls[0][1]['diet'], 'nonveg')
        self.assertEqual([d['id'] for d in tc_nv['cards']['dishes']], ['DB02'])
        self.assertIn('Classic Chicken Burger', tc_nv['response'])
        self.assertNotIn('Crispy Veg Burger', tc_nv['response'])

    def test_scenario_f_real_dataset_no_burger_never_substitutes_unrelated(self):
        """Using actual dataset JSON: burger -> 300 -> 500 -> biryani -> chinese works truthfully end-to-end."""
        Dish.objects.all().delete()
        Restaurant.objects.all().delete()
        data_dir = Path(__file__).resolve().parents[2] / 'dataset'
        rests = json.loads((data_dir / 'restaurants.json').read_text(encoding='utf-8'))
        dishes = json.loads((data_dir / 'dishes.json').read_text(encoding='utf-8'))
        Restaurant.objects.bulk_create([
            Restaurant(
                id=r['id'], name=r['name'], city=r['city'], cuisine=r['cuisine'],
                description=r['description'], lat=Decimal(str(r['lat'])), lng=Decimal(str(r['lng'])),
                rating=Decimal(str(r['rating'])), open_hours=r['open_hours'],
                is_open=r['is_open'], price_band=r['price_band'],
            )
            for r in rests
        ])
        Dish.objects.bulk_create([
            Dish(
                id=d['id'], restaurant_id=d['restaurant_id'], name=d['name'], veg_type=d['veg_type'],
                jain_friendly=d['jain_friendly'], spice_level=d['spice_level'], allergens=d['allergens'],
                price=Decimal(str(d['price'])), prep_minutes=d['prep_minutes'], rating=Decimal(str(d['rating'])),
            )
            for d in dishes
        ])

        caller = self._make_real_mcp_caller(self.veg_user)

        async def never_planner(msg, hist, tools):
            raise AssertionError(f'Unexpected planner call: {msg!r}')

        # 1. Veg burger under ₹300 -> honest unavailable message with real Bengaluru cuisines (NOT Biryani/Healthy/Seafood!)
        res = process_chat_message(
            self.veg_user, 'Search for veg burger under ₹300.',
            tool_caller=caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        cid = res['conversation_id']
        self.assertEqual(res['status'], 'completed')
        self.assertIsNone(res['cards'])
        self.assertEqual(self.calls[0][1]['query'], 'burger')
        self.assertEqual(self.calls[0][1]['diet'], 'veg')
        self.assertEqual(self.calls[0][1]['max_price'], 300.0)
        self.assertEqual(self.calls[0][2]['data']['restaurants'], [])
        self.assertIn('not currently available on the menu', res['response'].lower())
        self.assertIn("increasing the budget won't help", res['response'].lower())
        self.assertIn('Chinese', res['response'])
        self.assertNotIn('Biryani', res['response'])
        self.assertNotIn('Seafood', res['response'])
        self.assertNotIn('Healthy', res['response'])
        for unrelated in ('Dabeli', 'Rasmalai', 'Chole Bhature'):
            self.assertNotIn(unrelated, res['response'])

        # 2. Asking "anything" right after a 0-match burger search must NOT return generic dishes!
        res_any = process_chat_message(
            self.veg_user, 'anything', conversation_id=cid,
            tool_caller=caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(res_any['status'], 'completed')
        self.assertIsNone(res_any['cards'])
        self.assertIn('no matching veg burger was found within ₹300', res_any['response'].lower())

        # 3. Bare "biryani" switches from burger to Biryani cuisine & reports actual cities where Biryani exists!
        self.calls.clear()
        res_biryani = process_chat_message(
            self.veg_user, 'biryani', conversation_id=cid,
            tool_caller=caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(res_biryani['status'], 'completed')
        self.assertIsNone(res_biryani['cards'])
        self.assertEqual(self.calls[0][1]['cuisine'], 'Biryani')
        self.assertNotIn('query', self.calls[0][1])
        self.assertIn('not currently available in bengaluru', res_biryani['response'].lower())
        self.assertIn('Chennai', res_biryani['response'])
        self.assertIn('Hyderabad', res_biryani['response'])
        self.assertIn('Mumbai', res_biryani['response'])
        self.assertNotIn('burger', res_biryani['response'].lower())

        # 4. Bare "Chinese" (an actual Bengaluru cuisine!) returns real veg Chinese dishes!
        self.calls.clear()
        res_chinese = process_chat_message(
            self.veg_user, 'Chinese', conversation_id=cid,
            tool_caller=caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(res_chinese['status'], 'completed')
        self.assertEqual(self.calls[0][1]['cuisine'], 'Chinese')
        self.assertIsNotNone(res_chinese['cards'])
        self.assertTrue(len(res_chinese['cards']['dishes']) > 0)
        self.assertNotIn('burger', res_chinese['response'].lower())
