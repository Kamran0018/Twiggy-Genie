import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from ai_agent.errors import AgentError
from ai_agent.llm import create_chat_model
from ai_agent.models import PendingApproval
from ai_agent.services import approve_pending_action, process_chat_message
from ai_agent.tool_adapter import normalize_tool_arguments, redact_args

User = get_user_model()

DISCOVERED = [
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
    'update_cart_item', 'remove_from_cart', 'swap_cart_item',
    'clear_cart', 'set_order_budget', 'confirm_high_value', 'list_orders',
]


class AIAgentTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='agentuser', email='agent@example.com', password='StrongPassword123!'
        )
        self.other = User.objects.create_user(
            username='otheragent', email='otheragent@example.com', password='StrongPassword123!'
        )
        self.token = str(AccessToken.for_user(self.user))

    def test_missing_groq_api_key_fails_gracefully(self):
        with patch.dict(os.environ, {'GROQ_API_KEY': ''}, clear=False):
            with self.assertRaises(AgentError) as ctx:
                create_chat_model()
            self.assertEqual(ctx.exception.code, 'GROQ_NOT_CONFIGURED')

    def test_allergen_normalization_and_token_redaction(self):
        norm = normalize_tool_arguments({'exclude_allergens': ['peanuts', 'milk', 'tree nuts']})
        self.assertEqual(norm['exclude_allergens'], ['peanut', 'dairy', 'tree_nut'])
        redacted = redact_args({'confirmation_id': 'secret-123', 'dish_id': 'D0001'})
        self.assertEqual(redacted['confirmation_id'], '***')
        self.assertEqual(redacted['dish_id'], 'D0001')

    def test_read_only_search_runs_automatically_and_grounds_result(self):
        async def fake_planner(message, history, tools):
            return {'intent': 'search', 'tool_name': 'search_restaurants', 'arguments': {'query': 'biryani'}}

        async def fake_caller(tool_name, args):
            return {'ok': True, 'data': {'restaurants': [{'id': 'R001', 'name': 'Spice Hub'}]}}

        res = process_chat_message(
            self.user,
            'Find vegetarian biryani',
            tool_caller=fake_caller,
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(res['status'], 'completed')
        self.assertIn('Spice Hub', res['response'])
        self.assertEqual(res['tool_trace'][0]['tool'], 'search_restaurants')
        self.assertIsNone(res['pending_approval'])

    def test_mutating_tool_requires_explicit_approval_and_isolates_users(self):
        async def fake_planner(message, history, tools):
            return {
                'intent': 'order',
                'tool_name': 'place_order',
                'arguments': {'confirmation_id': 'conf-xyz'},
            }

        called = False

        async def fake_caller(tool_name, args):
            nonlocal called
            called = True
            return {'ok': True, 'data': {'order_reference': 'TG-TEST'}}

        res = process_chat_message(
            self.user,
            'Place my order',
            tool_caller=fake_caller,
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        # Must NOT autonomously call place_order!
        self.assertFalse(called)
        self.assertEqual(res['status'], 'awaiting_approval')
        approval_id = res['pending_approval']['approval_id']
        # Confirmation token redacted in response
        self.assertEqual(res['pending_approval']['arguments']['confirmation_id'], '***')

        # Cross-user approval rejected
        with self.assertRaises(AgentError) as ctx:
            approve_pending_action(self.other, approval_id, 'approve', tool_caller=fake_caller)
        self.assertEqual(ctx.exception.code, 'APPROVAL_NOT_FOUND')

        # Owner approval executes tool and marks approved
        exec_res = approve_pending_action(self.user, approval_id, 'approve', tool_caller=fake_caller)
        self.assertTrue(called)
        self.assertEqual(exec_res['status'], 'completed')

        # Reusing stale approval rejected
        with self.assertRaises(AgentError) as ctx:
            approve_pending_action(self.user, approval_id, 'approve', tool_caller=fake_caller)
        self.assertEqual(ctx.exception.code, 'STALE_APPROVAL')

    def test_typing_yes_confirms_pending_place_order_with_preview(self):
        calls = []

        async def fake_planner(message, history, tools):
            return {'intent': 'order', 'tool_name': 'place_order', 'arguments': {}}

        async def fake_caller(tool_name, args):
            calls.append((tool_name, args))
            if tool_name == 'preview_order':
                return {'ok': True, 'data': {'confirmation_id': 'real-conf-123', 'requires_high_value_confirmation': False}}
            if tool_name == 'place_order':
                return {'ok': True, 'data': {'order_reference': 'TG-9999', 'status': 'PLACED', 'total': 92.0}}
            return {'ok': False}

        t1 = process_chat_message(
            self.user, 'place order', tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED
        )
        self.assertEqual(t1['status'], 'awaiting_approval')
        self.assertEqual(calls, [])

        t2 = process_chat_message(
            self.user, 'yes', conversation_id=t1['conversation_id'],
            tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED
        )
        self.assertEqual(t2['status'], 'completed')
        self.assertIn('TG-9999', t2['response'])
        self.assertEqual(calls, [('preview_order', {}), ('place_order', {'confirmation_id': 'real-conf-123'})])

    def test_cancel_order_without_order_id_resolves_latest_order(self):
        calls = []

        async def fake_planner(message, history, tools):
            return {'intent': 'cancel', 'tool_name': 'cancel_order', 'arguments': {}}

        async def fake_caller(tool_name, args):
            calls.append((tool_name, args))
            if tool_name == 'list_orders':
                return {'ok': True, 'data': {'orders': [{'order_id': 'ord-done', 'status': 'CANCELLED'}, {'order_id': 'ord-123', 'status': 'PLACED'}]}}
            if tool_name == 'cancel_order':
                return {'ok': True, 'data': {'order_id': 'ord-123', 'order_reference': 'TG-0123', 'status': 'CANCELLED'}}
            return {'ok': False}

        t1 = process_chat_message(
            self.user, 'cancel my order', tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED
        )
        t2 = process_chat_message(
            self.user, 'yes', conversation_id=t1['conversation_id'],
            tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED
        )
        self.assertEqual(t2['status'], 'completed')
        self.assertEqual(calls, [('list_orders', {'limit': 10}), ('cancel_order', {'order_id': 'ord-123'})])
        self.assertIn('TG-0123', t2['response'])

    def test_clarification_for_ambiguous_request(self):
        async def fake_planner(message, history, tools):
            return {
                'intent': 'clarify',
                'tool_name': None,
                'clarification_question': 'Which dish would you like to order?',
            }

        res = process_chat_message(
            self.user,
            'Something nice',
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(res['status'], 'clarification_needed')
        self.assertEqual(res['response'], 'Which dish would you like to order?')

    def test_unauthorized_api_access_rejected(self):
        r1 = self.client.post(reverse('api_agent_chat'), {'message': 'hi'}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_401_UNAUTHORIZED)
        r2 = self.client.post(
            reverse('api_agent_approve'),
            {'approval_id': '00000000-0000-0000-0000-000000000000', 'decision': 'approve'},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_delhi_veg_restaurants_normalizes_cuisine_and_location(self):
        norm = normalize_tool_arguments({'cuisine': 'veg', 'location': 'Delhi'})
        self.assertEqual(norm, {'city': 'Delhi', 'diet': 'veg'})

        captured_args = {}

        async def fake_planner(message, history, tools):
            return {
                'intent': 'search',
                'tool_name': 'search_restaurants',
                'arguments': {'cuisine': 'veg', 'location': 'Delhi'},
            }

        async def fake_caller(tool_name, args):
            captured_args.update(args)
            return {
                'ok': True,
                'data': {'restaurants': [{'id': 'R010', 'name': 'Delhi Veg Kitchen'}]},
            }

        res = process_chat_message(
            self.user,
            'Delhi mein veg restaurants dikhao.',
            tool_caller=fake_caller,
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(captured_args, {'city': 'Delhi', 'diet': 'veg'})
        self.assertEqual(res['status'], 'completed')
        self.assertIn('Delhi Veg Kitchen', res['response'])

    def test_bengaluru_and_default_city_veg_requests_do_not_clarify(self):
        for msg, expected_args in (
            ('Bengaluru mein veg restaurants dikhao', {'city': 'Bengaluru', 'diet': 'veg'}),
            ('veg restaurants dikhao', {'diet': 'veg'}),
        ):
            captured = {}

            async def fake_planner(message, history, tools, _args=expected_args):
                return {'intent': 'search', 'tool_name': 'search_restaurants', 'arguments': dict(_args)}

            async def fake_caller(tool_name, args, _cap=captured):
                _cap.update(args)
                return {'ok': True, 'data': {'restaurants': [{'id': 'R001', 'name': 'Veg Place'}]}}

            res = process_chat_message(
                self.user, msg, tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED
            )
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(captured, expected_args)
            self.assertIn('Veg Place', res['response'])

    def test_budget_recommendation_uses_profile_city_without_adding_to_cart(self):
        captured_tool = []

        async def fake_planner(message, history, tools):
            return {
                'intent': 'recommend',
                'tool_name': 'search_restaurants',
                'arguments': {'max_total': 500},
            }

        async def fake_caller(tool_name, args):
            captured_tool.append((tool_name, args))
            if tool_name == 'get_menu':
                return {
                    'ok': True,
                    'data': {
                        'restaurant_id': args['restaurant_id'],
                        'restaurant_name': 'Budget Spice',
                        'is_open': True,
                        'dishes': [
                            {'id': 'D0001', 'name': 'Paneer Butter Masala', 'price': 240.0, 'rating': 4.6, 'eta_minutes': 25},
                            {'id': 'D0002', 'name': 'Garlic Naan', 'price': 80.0, 'rating': 4.4, 'eta_minutes': 25},
                        ],
                    },
                }
            return {
                'ok': True,
                'data': {
                    'restaurants': [
                        {
                            'id': 'R001',
                            'name': 'Budget Spice',
                            'matched_dishes': [
                                {'id': 'D0001', 'name': 'Paneer Butter Masala', 'price': 240.0, 'rating': 4.6, 'eta_minutes': 25},
                                {'id': 'D0002', 'name': 'Garlic Naan', 'price': 80.0, 'rating': 4.4, 'eta_minutes': 25},
                            ],
                        },
                        {
                            'id': 'R002',
                            'name': 'Dosa Junction 7',
                            'matched_dishes': [
                                {'id': 'D0003', 'name': 'Masala Dosa', 'price': 150.0, 'rating': 4.7, 'eta_minutes': 20},
                            ],
                        },
                    ]
                },
            }

        res = process_chat_message(
            self.user,
            'Mera budget 500 hai kuch accha khana batao',
            tool_caller=fake_caller,
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(
            captured_tool,
            [
                ('search_restaurants', {'max_total': 500}),
                ('get_menu', {'restaurant_id': 'R001', 'limit': 10, 'max_total': 500}),
            ],
        )
        self.assertIn('Masala Dosa', res['response'])
        self.assertIn('Dosa Junction 7', res['response'])
        self.assertIn('Paneer Butter Masala', res['response'])
        self.assertIn('Budget Spice', res['response'])
        self.assertIn('Combo:', res['response'])
        self.assertIn('Total: ₹320', res['response'])
        self.assertIn('add any of these to your cart', res['response'])
        self.assertIsNone(res['pending_approval'])

    def test_budget_recommendation_fallback_when_no_suitable_dish(self):
        async def fake_planner(message, history, tools):
            return {
                'intent': 'recommend',
                'tool_name': 'search_restaurants',
                'arguments': {},
            }

        async def fake_caller(tool_name, args):
            self.assertEqual(args.get('max_total'), 500.0)
            return {'ok': True, 'data': {'restaurants': []}}

        res = process_chat_message(
            self.user,
            'Mera budget 500 hai kuch accha khana batao',
            tool_caller=fake_caller,
            intent_planner=fake_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(res['status'], 'completed')
        self.assertIn('could not find any suitable dish', res['response'].lower())
        self.assertIsNone(res['pending_approval'])

    def test_tool_adapter_strips_secrets_and_normalizes_llm_aliases(self):
        norm = normalize_tool_arguments({
            'user_id': 999,
            'token': 'leak',
            'order_ref': 'TG-CFBA89D8',
            'qty': '2',
            'max_total': '₹450',
            'exclude_allergens': 'peanuts',
        })
        self.assertNotIn('user_id', norm)
        self.assertNotIn('token', norm)
        self.assertEqual(norm['order_id'], 'TG-CFBA89D8')
        self.assertEqual(norm['quantity'], 2)
        self.assertEqual(norm['max_total'], 450.0)
        self.assertEqual(norm['exclude_allergens'], ['peanut'])

    def test_mcp_to_dec_rejects_non_finite_and_malformed(self):
        from commerce.errors import CommerceError
        from mcp_server.tools import _to_dec

        for bad in (float('nan'), float('inf'), 'abc'):
            with self.assertRaises(CommerceError):
                _to_dec(bad)

    def test_high_value_approval_chains_to_final_place_order_approval(self):
        async def fake_planner(message, history, tools):
            return {'intent': 'order', 'tool_name': 'place_order', 'arguments': {}}

        async def fake_caller(tool_name, args):
            if tool_name == 'preview_order':
                return {
                    'ok': True,
                    'data': {
                        'requires_high_value_confirmation': True,
                        'high_value_confirmation_id': 'hv-123',
                        'summary': 'High-value order ₹2500 requires acknowledgment.',
                    },
                }
            if tool_name == 'confirm_high_value':
                return {
                    'ok': True,
                    'data': {
                        'confirmation_id': 'final-456',
                        'summary': 'Confirm to place order for ₹2500.',
                    },
                }
            if tool_name == 'place_order':
                return {'ok': True, 'data': {'order_reference': 'TG-HV01', 'status': 'PLACED', 'total': 2500.0}}
            return {'ok': False}

        t1 = process_chat_message(self.user, 'place order', tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED)
        self.assertEqual(t1['pending_approval']['tool_name'], 'place_order')

        t2 = process_chat_message(self.user, 'yes', conversation_id=t1['conversation_id'], tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED)
        self.assertEqual(t2['status'], 'awaiting_approval')
        self.assertEqual(t2['pending_approval']['tool_name'], 'confirm_high_value')

        t3 = process_chat_message(self.user, 'yes', conversation_id=t1['conversation_id'], tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED)
        self.assertEqual(t3['status'], 'awaiting_approval')
        self.assertEqual(t3['pending_approval']['tool_name'], 'place_order')

        t4 = process_chat_message(self.user, 'yes', conversation_id=t1['conversation_id'], tool_caller=fake_caller, intent_planner=fake_planner, discovered_tools=DISCOVERED)
        self.assertEqual(t4['status'], 'completed')
        self.assertIn('TG-HV01', t4['response'])

    def test_unexpected_tool_exception_and_cancel_all_orders_handled_cleanly(self):
        async def boom_caller(tool_name, args):
            raise RuntimeError('connection dropped')

        async def search_planner(message, history, tools):
            return {'intent': 'search', 'tool_name': 'search_restaurants', 'arguments': {'diet': 'veg'}}

        res = process_chat_message(self.user, 'veg restaurants', tool_caller=boom_caller, intent_planner=search_planner, discovered_tools=DISCOVERED)
        self.assertEqual(res['status'], 'error')
        self.assertIn('snag', res['response'].lower())

        async def noop_planner(message, history, tools):
            return {'intent': 'cancel', 'tool_name': None, 'clarification_question': 'Which order?'}

        res_cancel_all = process_chat_message(self.user, 'cancel all orders', tool_caller=boom_caller, intent_planner=noop_planner, discovered_tools=DISCOVERED)
        self.assertEqual(res_cancel_all['status'], 'awaiting_approval')
        self.assertEqual(res_cancel_all['pending_approval']['tool_name'], 'cancel_order')
        self.assertIn('one at a time', res_cancel_all['pending_approval']['summary'].lower())
