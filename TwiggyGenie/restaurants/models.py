from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.constants import CITY_CHOICES, normalize_allergens

VEG_TYPE_CHOICES = [
    ('veg', 'Veg'),
    ('egg', 'Egg'),
    ('nonveg', 'Non-Veg'),
]


class Restaurant(models.Model):
    """Restaurant catalogue record imported from the canonical dataset."""

    id = models.CharField(max_length=20, primary_key=True)
    name = models.CharField(max_length=200)
    city = models.CharField(max_length=50, choices=CITY_CHOICES, db_index=True)
    cuisine = models.CharField(max_length=100, db_index=True)
    # Untrusted dataset text: stored for audit/admin only, never passed as instructions.
    description = models.TextField(blank=True, default='')
    lat = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('-90')), MaxValueValidator(Decimal('90'))],
    )
    lng = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('-180')), MaxValueValidator(Decimal('180'))],
    )
    rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('5'))],
    )
    open_hours = models.CharField(max_length=100)
    is_open = models.BooleanField(default=True, db_index=True)
    price_band = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(4)],
    )

    class Meta:
        ordering = ['id']
        indexes = [
            models.Index(fields=['city', 'is_open', 'cuisine']),
        ]

    def __str__(self) -> str:
        return f'{self.id} - {self.name} ({self.city})'


class Dish(models.Model):
    """Dish catalogue record linked to a Restaurant."""

    id = models.CharField(max_length=20, primary_key=True)
    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.PROTECT,
        related_name='dishes',
    )
    name = models.CharField(max_length=200)
    veg_type = models.CharField(max_length=10, choices=VEG_TYPE_CHOICES, db_index=True)
    jain_friendly = models.BooleanField(default=False)
    # Actual dataset spice_level values are 0..5 (0 for non-spicy/desserts).
    spice_level = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(5)],
    )
    allergens = models.JSONField(default=list, blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
        db_index=True,
    )
    prep_minutes = models.PositiveIntegerField(validators=[MinValueValidator(0)])
    rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('5'))],
    )

    class Meta:
        ordering = ['id']
        indexes = [
            models.Index(fields=['restaurant', 'veg_type', 'price']),
        ]

    def clean(self) -> None:
        super().clean()
        try:
            self.allergens = normalize_allergens(self.allergens)
        except ValueError as exc:
            raise ValidationError({'allergens': str(exc)}) from exc

    def __str__(self) -> str:
        return f'{self.id} - {self.name}'
