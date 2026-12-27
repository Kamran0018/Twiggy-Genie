from django.contrib import admin
from django.urls import include, path

from accounts.views import EvalTokenAPIView
from ai_agent.api_views import (
    AgentApproveAPIView,
    AgentChatAPIView,
    AgentChatStreamAPIView,
    AudioTranscribeAPIView,
    ConversationClearAPIView,
    ConversationDetailAPIView,
    ConversationListAPIView,
)
from ai_agent.views import chat_dashboard
from carts.api_views import (
    CartAPIView,
    CartBudgetAPIView,
    CartConstraintsAPIView,
    CartItemDetailAPIView,
    CartItemsAPIView,
    CartSwapAPIView,
)
from orders.api_views import (
    OrderCancelAPIView,
    OrderDetailAPIView,
    OrderHighValueConfirmAPIView,
    OrderListAPIView,
    OrderListStreamAPIView,
    OrderPlaceAPIView,
    OrderPreviewAPIView,
    OrderStreamAPIView,
    OrderTrackAPIView,
)
from restaurants.api_views import RestaurantMenuAPIView, RestaurantSearchAPIView
from TwiggyGenie.views import home

urlpatterns = [
    path('', home, name='home'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('restaurants/', include('restaurants.urls')),
    path('cart/', include('carts.urls')),
    path('orders/', include('orders.urls')),
    path('chat/', chat_dashboard, name='chat_dashboard'),
    path('api/auth/', include('accounts.api_urls')),
    # Exact mandatory endpoint without required trailing slash
    path('api/eval/token', EvalTokenAPIView.as_view(), name='api_eval_token'),
    # Module 04 restaurant search and menu APIs (no required trailing slash)
    path('api/restaurants', RestaurantSearchAPIView.as_view(), name='api_restaurants'),
    path('api/restaurants/<str:restaurant_id>/menu', RestaurantMenuAPIView.as_view(), name='api_restaurant_menu'),
    # Module 05 cart APIs (no required trailing slash)
    path('api/cart', CartAPIView.as_view(), name='api_cart'),
    path('api/cart/items', CartItemsAPIView.as_view(), name='api_cart_items'),
    path('api/cart/items/<str:dish_id>', CartItemDetailAPIView.as_view(), name='api_cart_item_detail'),
    path('api/cart/swap', CartSwapAPIView.as_view(), name='api_cart_swap'),
    path('api/cart/constraints', CartConstraintsAPIView.as_view(), name='api_cart_constraints'),
    path('api/cart/budget', CartBudgetAPIView.as_view(), name='api_cart_budget'),
    # Module 06 & 11 order APIs (no required trailing slash; keep 'stream' before '<str:order_id>')
    path('api/orders/preview', OrderPreviewAPIView.as_view(), name='api_order_preview'),
    path('api/orders/high-value-confirmation', OrderHighValueConfirmAPIView.as_view(), name='api_order_high_value'),
    path('api/orders/place', OrderPlaceAPIView.as_view(), name='api_order_place'),
    path('api/orders/stream', OrderListStreamAPIView.as_view(), name='api_orders_stream'),
    path('api/orders', OrderListAPIView.as_view(), name='api_orders'),
    path('api/orders/<str:order_id>', OrderDetailAPIView.as_view(), name='api_order_detail'),
    path('api/orders/<str:order_id>/track', OrderTrackAPIView.as_view(), name='api_order_track'),
    path('api/orders/<str:order_id>/stream', OrderStreamAPIView.as_view(), name='api_order_stream'),
    path('api/orders/<str:order_id>/cancel', OrderCancelAPIView.as_view(), name='api_order_cancel'),
    # Module 08 & 11 AI agent APIs (no required trailing slash)
    path('api/agent/chat/stream', AgentChatStreamAPIView.as_view(), name='api_agent_chat_stream'),
    path('api/agent/transcribe', AudioTranscribeAPIView.as_view(), name='api_agent_transcribe'),
    path('api/agent/chat', AgentChatAPIView.as_view(), name='api_agent_chat'),
    path('api/agent/approve', AgentApproveAPIView.as_view(), name='api_agent_approve'),
    path('api/agent/conversations', ConversationListAPIView.as_view(), name='api_agent_conversations'),
    path('api/agent/conversations/<str:conversation_id>', ConversationDetailAPIView.as_view(), name='api_agent_conversation_detail'),
    path('api/agent/conversations/<str:conversation_id>/clear', ConversationClearAPIView.as_view(), name='api_agent_conversation_clear'),
]

handler400 = 'TwiggyGenie.error_views.bad_request_view'
handler403 = 'TwiggyGenie.error_views.permission_denied_view'
handler404 = 'TwiggyGenie.error_views.page_not_found_view'
handler500 = 'TwiggyGenie.error_views.server_error_view'
