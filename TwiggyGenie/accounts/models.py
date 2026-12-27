from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .constants import CITY_CHOICES, DIET_CHOICES, normalize_allergens


class User(AbstractUser):
    """Custom User model for Twiggy Genie."""

    is_eval = models.BooleanField(default=False)

    def __str__(self) -> str:
        return self.username


class UserProfile(models.Model):
    """Food preferences and delivery details linked 1-to-1 with User."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    phone_number = models.CharField(max_length=20, blank=True, default='')
    address = models.TextField(blank=True, default='')
    city = models.CharField(max_length=50, choices=CITY_CHOICES, default='Bengaluru')
    diet = models.CharField(max_length=20, choices=DIET_CHOICES, default='veg')
    allergens = models.JSONField(default=list, blank=True)
    default_budget = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('500.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('-90')), MaxValueValidator(Decimal('90'))],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('-180')), MaxValueValidator(Decimal('180'))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self) -> None:
        super().clean()
        try:
            self.allergens = normalize_allergens(self.allergens)
        except ValueError as exc:
            raise ValidationError({'allergens': str(exc)}) from exc

    def __str__(self) -> str:
        return f'{self.user.username} ({self.diet}, {self.city})'
