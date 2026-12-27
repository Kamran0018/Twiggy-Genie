from django.contrib import admin

from .models import Dish, Restaurant


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'city', 'cuisine', 'rating', 'is_open', 'price_band')
    list_filter = ('city', 'cuisine', 'is_open', 'price_band')
    search_fields = ('id', 'name', 'city', 'cuisine')
    ordering = ('id',)


@admin.register(Dish)
class DishAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'restaurant', 'veg_type', 'jain_friendly', 'spice_level', 'price', 'prep_minutes', 'rating')
    list_filter = ('veg_type', 'jain_friendly', 'spice_level', 'restaurant__city')
    search_fields = ('id', 'name', 'restaurant__id', 'restaurant__name')
    ordering = ('id',)
