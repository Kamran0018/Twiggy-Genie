from django.urls import path

from . import views

urlpatterns = [
    path('', views.cart_page, name='cart_page'),
    path('add/<str:dish_id>/', views.cart_add_view, name='cart_add'),
    path('update/<str:dish_id>/', views.cart_update_view, name='cart_update'),
    path('remove/<str:dish_id>/', views.cart_remove_view, name='cart_remove'),
    path('clear/', views.cart_clear_view, name='cart_clear'),
    path('budget/', views.cart_budget_view, name='cart_budget'),
]
