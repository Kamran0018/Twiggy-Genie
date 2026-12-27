import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from accounts.constants import DIET_CHOICES
from restaurants.models import Dish


class Cart(models.Model):
    """User shopping cart with persisted safety constraints and optimistic versioning."""

    STATUS_ACTIVE = 'ACTIVE'
    STATUS_CONVERTED = 'CONVERTED'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_CONVERTED, 'Converted'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='carts',
    )
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    currency = models.CharField(max_length=3, default='INR')
    effective_budget = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    max_eta_minutes = models.PositiveIntegerField(null=True, blank=True)
    extra_excluded_allergens = models.JSONField(default=list, blank=True)
    requested_diet = models.CharField(max_length=20, choices=DIET_CHOICES, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user'],
                condition=Q(status='ACTIVE'),
                name='unique_active_cart_per_user',
            ),
        ]
        indexes = [
            models.Index(fields=['user', 'status']),
        ]

    def __str__(self) -> str:
        return f'Cart({self.user_id}, {self.status}, v{self.version})'


class CartItem(models.Model):
    """Line item inside a Cart; prices are always read live from Dish."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    dish = models.ForeignKey(Dish, on_delete=models.PROTECT, related_name='cart_items')
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(50)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['cart', 'dish'], name='unique_cart_dish'),
            models.CheckConstraint(
                condition=Q(quantity__gte=1) & Q(quantity__lte=50),
                name='cartitem_quantity_1_to_50',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.dish_id} x {self.quantity}'
