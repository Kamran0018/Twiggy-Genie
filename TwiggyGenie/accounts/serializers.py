from decimal import Decimal

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .constants import (
    normalize_allergens,
    normalize_city,
    normalize_diet,
)
from .models import User, UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.EmailField(source='user.email', read_only=True)
    city = serializers.CharField()
    diet = serializers.CharField()
    allergens = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )
    default_budget = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
    )

    class Meta:
        model = UserProfile
        fields = (
            'username',
            'email',
            'phone_number',
            'address',
            'city',
            'diet',
            'allergens',
            'default_budget',
            'latitude',
            'longitude',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('username', 'email', 'created_at', 'updated_at')

    def validate_city(self, value: str) -> str:
        try:
            return normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_diet(self, value: str) -> str:
        try:
            return normalize_diet(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_allergens(self, value) -> list[str]:
        try:
            return normalize_allergens(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    email = serializers.EmailField(required=True)
    city = serializers.CharField(write_only=True, required=False, default='Bengaluru')
    diet = serializers.CharField(write_only=True, required=False, default='veg')
    allergens = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
        default=list,
    )
    default_budget = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        write_only=True,
        required=False,
        default=Decimal('500.00'),
    )
    phone_number = serializers.CharField(write_only=True, required=False, allow_blank=True, default='')
    address = serializers.CharField(write_only=True, required=False, allow_blank=True, default='')

    class Meta:
        model = User
        fields = (
            'username',
            'email',
            'password',
            'first_name',
            'last_name',
            'phone_number',
            'address',
            'city',
            'diet',
            'allergens',
            'default_budget',
        )

    def validate_email(self, value: str) -> str:
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return email

    def validate_city(self, value: str) -> str:
        try:
            return normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_diet(self, value: str) -> str:
        try:
            return normalize_diet(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_allergens(self, value) -> list[str]:
        try:
            return normalize_allergens(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def create(self, validated_data: dict) -> User:
        profile_data = {
            'phone_number': validated_data.pop('phone_number', ''),
            'address': validated_data.pop('address', ''),
            'city': validated_data.pop('city', 'Bengaluru'),
            'diet': validated_data.pop('diet', 'veg'),
            'allergens': validated_data.pop('allergens', []),
            'default_budget': validated_data.pop('default_budget', Decimal('500.00')),
        }
        password = validated_data.pop('password')
        with transaction.atomic():
            user = User.objects.create_user(password=password, **validated_data)
            UserProfile.objects.create(user=user, **profile_data)
        return user


class EvalTokenSerializer(serializers.Serializer):
    diet = serializers.CharField(required=True)
    allergens = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )
    city = serializers.CharField(required=True)
    budget = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        default=Decimal('500.00'),
    )

    def validate_diet(self, value: str) -> str:
        try:
            return normalize_diet(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_city(self, value: str) -> str:
        try:
            return normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_allergens(self, value) -> list[str]:
        try:
            return normalize_allergens(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
