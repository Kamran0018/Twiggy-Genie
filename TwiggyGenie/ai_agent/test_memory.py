from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from ai_agent.services import process_chat_message

User = get_user_model()

DISCOVERED = [
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
    'update_cart_item', 'remove_from_cart', 'swap_cart_item',
    'clear_cart', 'set_order_budget', 'confirm_high_value', 'list_orders',
]


class ConversationMemoryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='memuser', email='mem@example.com', password='StrongPassword123!'
        )
        self.other = User.objects.create_user(
            username='othermem', email='othermem@example.com', password='StrongPassword123!'
        )
        self.token = str(AccessToken.for_user(self.user))
        self.other_token = str(AccessToken.for_user(self.other))

    def _auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token or self.token}')

    def test_follow_up_context_persists_and_isolated_per_conversation(self):
        async def search_planner(msg, history, tools):
            return {'intent': 'search', 'tool_name': 'search_restaurants', 'arguments': {'query': 'biryani'}}

        async def search_caller(name, args):
            return {
                'ok': True,
                'data': {
                    'restaurants': [
                        {
                            'id': 'R001',
                            'name': 'Spice Garden',
                            'matched_dishes': [{'id': 'D0001', 'name': 'Veg Biryani'}],
                        }
                    ]
                },
            }

        t1 = process_chat_message(
            self.user,
            'Find vegetarian biryani',
            tool_caller=search_caller,
            intent_planner=search_planner,
            discovered_tools=DISCOVERED,
        )
        conv_id = t1['conversation_id']
        self.assertEqual(t1['last_context']['last_restaurant_id'], 'R001')
        self.assertEqual(t1['last_context']['last_dishes'][0]['id'], 'D0001')

        # Second turn loads persisted history and context
        captured_history = []

        async def menu_planner(msg, history, tools):
            captured_history.extend(history)
            return {'intent': 'menu', 'tool_name': 'get_menu', 'arguments': {'restaurant_id': 'R001'}}

        async def menu_caller(name, args):
            return {
                'ok': True,
                'data': {
                    'restaurant_id': 'R001',
                    'is_open': True,
                    'dishes': [{'id': 'D0001', 'name': 'Veg Biryani'}],
                },
            }

        t2 = process_chat_message(
            self.user,
            'Show its menu',
            conversation_id=conv_id,
            tool_caller=menu_caller,
            intent_planner=menu_planner,
            discovered_tools=DISCOVERED,
        )
        self.assertEqual(t2['conversation_id'], conv_id)
        self.assertTrue(len(captured_history) >= 2)

        # List & get own conversation
        self._auth(self.token)
        list_res = self.client.get(reverse('api_agent_conversations'))
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data['conversations']), 1)

        get_res = self.client.get(reverse('api_agent_conversation_detail', args=[conv_id]))
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(get_res.data['messages']), 4)

        # Cross-user access blocked
        self._auth(self.other_token)
        cross_get = self.client.get(reverse('api_agent_conversation_detail', args=[conv_id]))
        self.assertEqual(cross_get.status_code, status.HTTP_404_NOT_FOUND)
        cross_del = self.client.delete(reverse('api_agent_conversation_detail', args=[conv_id]))
        self.assertEqual(cross_del.status_code, status.HTTP_404_NOT_FOUND)

        # Owner can delete conversation
        self._auth(self.token)
        del_res = self.client.delete(reverse('api_agent_conversation_detail', args=[conv_id]))
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)
