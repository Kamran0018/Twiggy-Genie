from django.contrib import admin

from .models import Order, OrderConfirmation, OrderItem, OrderStatusEvent


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('dish_id_snapshot', 'dish_name', 'unit_price', 'quantity', 'line_total', 'veg_type', 'jain_friendly')


class OrderStatusEventInline(admin.TabularInline):
    model = OrderStatusEvent
    extra = 0
    readonly_fields = ('previous_status', 'new_status', 'message', 'timestamp')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_reference', 'user', 'restaurant', 'status', 'total', 'delivery_city', 'created_at')
    list_filter = ('status', 'delivery_city')
    search_fields = ('order_reference', 'user__username', 'restaurant__name')
    inlines = (OrderItemInline, OrderStatusEventInline)


@admin.register(OrderConfirmation)
class OrderConfirmationAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'token_type', 'cart_version', 'expires_at', 'consumed_at', 'invalidated_at')
    list_filter = ('token_type', 'high_value_approved')
    readonly_fields = ('token_hash', 'profile_snapshot_hash', 'order_snapshot_hash')


@admin.register(OrderStatusEvent)
class OrderStatusEventAdmin(admin.ModelAdmin):
    list_display = ('order', 'previous_status', 'new_status', 'timestamp')
    list_filter = ('new_status',)
