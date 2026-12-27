"""Module 14: Smart recommendations, intelligent cart assistant, references, and 8-step MCP journey."""

import asyncio
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import UserProfile
from ai_agent.mcp_transport import call_mcp_tool_inprocess, discover_mcp_tools_inprocess
from ai_agent.services import approve_pending_action, process_chat_message
from carts.services import view_cart
from restaurants.models import Dish, Restaurant

User = get_user_model()

DISCOVERED = [
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
    'update_cart_item', 'remove_from_cart', 'swap_cart_item',
    'clear_cart', 'set_order_budget', 'confirm_high_value', 'list_orders',
]


class Module14BonusFeaturesTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='m14user', email='m14@example.com', password='StrongPassword123!'
        )
        UserProfile.objects.create(
            user=self.user, city='Bengaluru', diet='veg', allergens=['peanut'], default_budget=Decimal('500.00'),
        )
        self.token = str(AccessToken.for_user(self.user))

        self.r1 = Restaurant.objects.create(
            id='R801', name='Dosa Lounge', city='Bengaluru', cuisine='South Indian',
            description='Safe test.', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.70'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        self.r2 = Restaurant.objects.create(
            id='R802', name='Chaat House', city='Bengaluru', cuisine='Street Food',
            description='Safe test.', lat=Decimal('12.971600'), lng=Decimal('77.594600'),
            rating=Decimal('4.50'), open_hours='10:00-22:00', is_open=True, price_band=2,
        )
        Dish.objects.create(
            id='D801', restaurant=self.r1, name='Masala Dosa', veg_type='veg',
            jain_friendly=True, spice_level=2, allergens=['dairy'],
            price=Decimal('180.00'), prep_minutes=12, rating=Decimal('4.80'),
        )
        Dish.objects.create(
            id='D802', restaurant=self.r1, name='Filter Coffee', veg_type='veg',
            jain_friendly=True, spice_level=0, allergens=['dairy'],
            price=Decimal('70.00'), prep_minutes=5, rating=Decimal('4.60'),
        )
        Dish.objects.create(
            id='D803', restaurant=self.r2, name='Vada Pav', veg_type='veg',
            jain_friendly=False, spice_level=3, allergens=['gluten'],
            price=Decimal('110.00'), prep_minutes=10, rating=Decimal('4.70'),
        )

    async def _mcp_caller(self, tool_name, args):
        return await call_mcp_tool_inprocess(self.token, tool_name, args)

    def test_smart_recommendations_reasons_cards_and_references(self):
        async def rec_planner(msg, hist, tools):
            return {'intent': 'recommend', 'tool_name': 'search_restaurants', 'arguments': {'max_total': 500, 'diet': 'veg'}}

        r1 = process_chat_message(
            self.user, 'Mera budget 500 hai kuch accha khana batao',
            tool_caller=self._mcp_caller, intent_planner=rec_planner, discovered_tools=DISCOVERED,
        )
        cid = r1['conversation_id']
        self.assertEqual(r1['status'], 'completed')
        # Cards carry trusted dataset fields: cuisine, jain_friendly, allergens, reason
        top_card = r1['cards']['dishes'][0]
        self.assertIn('reason', top_card)
        self.assertTrue(bool(top_card['reason']))
        self.assertIn(top_card['cuisine'], ('South Indian', 'Street Food'))
        self.assertIn('allergens', top_card)
        self.assertIn('jain_friendly', top_card)

        # "show another" advances to next real recommendation option without repeating index 0
        async def never_planner(msg, hist, tools):
            raise AssertionError(f'Unexpected planner call: {msg!r}')

        r_next = process_chat_message(
            self.user, 'show another', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_next['status'], 'awaiting_approval')
        self.assertIn('Another option:', r_next['response'])
        next_dish_id = r_next['pending_approval']['arguments']['dish_id']
        self.assertNotEqual(next_dish_id, top_card['id'])

        # "add two Masala Dosa" extracts quantity=2 and requires explicit approval
        r_qty = process_chat_message(
            self.user, 'Add two Masala Dosa', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_qty['status'], 'awaiting_approval')
        self.assertEqual(r_qty['pending_approval']['arguments'], {'dish_id': 'D801', 'quantity': 2})
        self.assertEqual(view_cart(self.user)['items'], [])

        # Confirm via "yes" -> adds 2x Masala Dosa = ₹360
        r_ok = process_chat_message(
            self.user, 'yes', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_ok['status'], 'completed')
        self.assertEqual(r_ok['response'], 'Added successfully. Your cart total is ₹360.')

        # "Show my remaining budget" -> real MCP view_cart check
        r_bud = process_chat_message(
            self.user, 'Show my remaining budget', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_bud['status'], 'completed')
        self.assertIn('₹360', r_bud['response'])
        self.assertIn('₹140', r_bud['response'])

        # "Make my cart under ₹200" -> MUST NOT silently remove items!
        r_cap = process_chat_message(
            self.user, 'Make my cart under ₹200', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_cap['status'], 'clarification_needed')
        self.assertIn('will not remove items automatically', r_cap['response'].lower())
        self.assertEqual(view_cart(self.user)['total'], 360.0)

        # "Remove the last item" -> queries live cart, creates PendingApproval (never silently removes)
        r_rem = process_chat_message(
            self.user, 'Remove the last item', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_rem['status'], 'awaiting_approval')
        self.assertEqual(r_rem['pending_approval']['tool_name'], 'remove_from_cart')
        self.assertEqual(r_rem['pending_approval']['arguments']['dish_id'], 'D801')
        self.assertEqual(view_cart(self.user)['total'], 360.0)

        # Approve removal -> cart emptied
        r_rem_ok = process_chat_message(
            self.user, 'yes', conversation_id=cid,
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r_rem_ok['status'], 'completed')
        self.assertEqual(view_cart(self.user)['items'], [])

    def test_complete_8_step_user_journey_via_mcp(self):
        # 1. Search restaurants
        s = asyncio.run(self._mcp_caller('search_restaurants', {'diet': 'veg'}))
        self.assertTrue(s['ok'])
        self.assertEqual({r['id'] for r in s['data']['restaurants']}, {'R801', 'R802'})

        # 2. Find specific dish (Masala Dosa)
        d = asyncio.run(self._mcp_caller('search_restaurants', {'query': 'Masala Dosa', 'diet': 'veg'}))
        self.assertTrue(d['ok'])
        self.assertEqual([x['id'] for x in d['data']['restaurants'][0]['matched_dishes']], ['D801'])

        # 3. Add dish to cart
        a = asyncio.run(self._mcp_caller('add_to_cart', {'dish_id': 'D801', 'quantity': 1}))
        self.assertTrue(a['ok'])

        # 4. View cart
        vc = asyncio.run(self._mcp_caller('view_cart', {}))
        self.assertTrue(vc['ok'])
        self.assertEqual(vc['data']['total'], 180.0)

        # 5. Preview order
        pr = asyncio.run(self._mcp_caller('preview_order', {}))
        self.assertTrue(pr['ok'])
        conf_id = pr['data']['confirmation_id']

        # 6. Confirm (place) order
        po = asyncio.run(self._mcp_caller('place_order', {'confirmation_id': conf_id}))
        self.assertTrue(po['ok'])
        ref = po['data']['order_reference']
        self.assertEqual(po['data']['status'], 'PLACED')

        # 7. Track order
        tr = asyncio.run(self._mcp_caller('track_order', {'order_id': ref}))
        self.assertTrue(tr['ok'])
        self.assertEqual(tr['data']['status'], 'PLACED')

        # 8. Cancel eligible order
        ca = asyncio.run(self._mcp_caller('cancel_order', {'order_id': ref, 'reason': 'Done testing'}))
        self.assertTrue(ca['ok'])
        self.assertEqual(ca['data']['status'], 'CANCELLED')

    def test_this_one_reference_resolves_top_recommendation(self):
        async def rec_planner(msg, hist, tools):
            return {'intent': 'recommend', 'tool_name': 'search_restaurants', 'arguments': {'max_total': 500, 'diet': 'veg'}}

        r1 = process_chat_message(
            self.user, 'Mera budget 500 hai kuch accha khana batao',
            tool_caller=self._mcp_caller, intent_planner=rec_planner, discovered_tools=DISCOVERED,
        )
        top_id = r1['cards']['dishes'][0]['id']

        async def never_planner(msg, hist, tools):
            raise AssertionError('Should resolve "add this" deterministically!')

        r2 = process_chat_message(
            self.user, 'add this', conversation_id=r1['conversation_id'],
            tool_caller=self._mcp_caller, intent_planner=never_planner, discovered_tools=DISCOVERED,
        )
        self.assertEqual(r2['status'], 'awaiting_approval')
        self.assertEqual(r2['pending_approval']['arguments']['dish_id'], top_id)
