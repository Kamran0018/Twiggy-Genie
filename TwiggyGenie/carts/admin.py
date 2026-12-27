from django.contrib import admin

from .models import Cart, CartItem


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'status', 'version', 'effective_budget', 'max_eta_minutes', 'updated_at')
    list_filter = ('status', 'currency')
    search_fields = ('user__username', 'user__email')
    inlines = (CartItemInline,)


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'cart', 'dish', 'quantity')
    search_fields = ('dish__id', 'dish__name')
