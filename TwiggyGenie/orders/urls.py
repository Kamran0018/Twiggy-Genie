from django.urls import path

from . import views

urlpatterns = [
    path('', views.order_list_view, name='order_list'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('checkout/high-value/', views.checkout_high_value_view, name='checkout_high_value'),
    path('checkout/place/', views.checkout_place_view, name='checkout_place'),
    path('<str:order_id>/', views.order_detail_view, name='order_detail'),
    path('<str:order_id>/cancel/', views.order_cancel_view, name='order_cancel'),
]
