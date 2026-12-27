import uuid

from django.conf import settings
from django.db import models

from carts.models import Cart
from restaurants.models import Dish, Restaurant


class Order(models.Model):
    """Placed food order with immutable delivery, budget, and preference snapshots."""

    STATUS_PLACED = 'PLACED'
    STATUS_ACCEPTED = 'ACCEPTED'
    STATUS_PREPARING = 'PREPARING'
    STATUS_OUT_FOR_DELIVERY = 'OUT_FOR_DELIVERY'
    STATUS_DELIVERED = 'DELIVERED'
    STATUS_CANCELLED = 'CANCELLED'

    STATUS_CHOICES = [
        (STATUS_PLACED, 'Placed'),
        (STATUS_ACCEPTED, 'Accepted'),
        (STATUS_PREPARING, 'Preparing'),
        (STATUS_OUT_FOR_DELIVERY, 'Out for Delivery'),
        (STATUS_DELIVERED, 'Delivered'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_reference = models.CharField(max_length=32, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='orders',
    )
    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.PROTECT,
        related_name='orders',
    )
    source_cart = models.OneToOneField(
        Cart,
        on_delete=models.PROTECT,
        related_name='order',
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PLACED, db_index=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    fees = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    effective_budget_snapshot = models.DecimalField(max_digits=12, decimal_places=2)
    delivery_address = models.TextField(blank=True, default='')
    delivery_city = models.CharField(max_length=50)
    delivery_eta_minutes = models.PositiveIntegerField()
    location_is_estimated = models.BooleanField(default=False)
    diet_snapshot = models.CharField(max_length=20)
    allergens_snapshot = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self) -> str:
        return f'{self.order_reference} ({self.status})'


class OrderItem(models.Model):
    """Immutable purchase snapshot of a dish inside an Order."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    dish = models.ForeignKey(Dish, on_delete=models.PROTECT, related_name='order_items')
    dish_id_snapshot = models.CharField(max_length=20)
    dish_name = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    veg_type = models.CharField(max_length=10)
    jain_friendly = models.BooleanField(default=False)
    allergens_snapshot = models.JSONField(default=list, blank=True)

    def __str__(self) -> str:
        return f'{self.dish_id_snapshot} x {self.quantity}'


class OrderConfirmation(models.Model):
    """Single-use, expiring confirmation or high-value challenge token (hashed only)."""

    TYPE_FINAL = 'FINAL'
    TYPE_HIGH_VALUE = 'HIGH_VALUE'
    TYPE_CHOICES = [
        (TYPE_FINAL, 'Final Order Confirmation'),
        (TYPE_HIGH_VALUE, 'High-Value Challenge'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_FINAL)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='order_confirmations',
    )
    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name='confirmations',
    )
    cart_version = models.PositiveIntegerField()
    profile_snapshot_hash = models.CharField(max_length=64)
    order_snapshot_hash = models.CharField(max_length=64)
    token_hash = models.CharField(max_length=64, unique=True)
    high_value_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['user', 'expires_at']),
            models.Index(fields=['cart', 'token_type']),
        ]

    def __str__(self) -> str:
        return f'Confirmation({self.token_type}, cart={self.cart_id}, v{self.cart_version})'


class OrderStatusEvent(models.Model):
    """Immutable audit log of order status transitions."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_events')
    previous_status = models.CharField(max_length=24, blank=True, default='')
    new_status = models.CharField(max_length=24, choices=Order.STATUS_CHOICES)
    message = models.CharField(max_length=255, blank=True, default='')
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['timestamp', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'new_status'],
                name='unique_order_status_event',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.order.order_reference}: {self.previous_status} -> {self.new_status}'
