from decimal import Decimal

from rest_framework import serializers


class AddCartItemSerializer(serializers.Serializer):
    dish_id = serializers.CharField(required=True, max_length=20)
    quantity = serializers.IntegerField(min_value=1, max_value=50, required=False, default=1)
    max_total = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'), required=False
    )
    max_eta_minutes = serializers.IntegerField(min_value=1, required=False)
    exclude_allergens = serializers.ListField(
        child=serializers.CharField(), required=False, default=list
    )
    diet = serializers.CharField(required=False, allow_blank=True)
    expected_cart_version = serializers.IntegerField(min_value=1, required=False)


class UpdateCartItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=0, max_value=50, required=True)
    expected_cart_version = serializers.IntegerField(min_value=1, required=False)


class SwapCartItemSerializer(serializers.Serializer):
    old_dish_id = serializers.CharField(required=True, max_length=20)
    new_dish_id = serializers.CharField(required=True, max_length=20)
    quantity = serializers.IntegerField(min_value=1, max_value=50, required=False)
    expected_cart_version = serializers.IntegerField(min_value=1, required=False)


class CartConstraintsSerializer(serializers.Serializer):
    max_total = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'), required=False
    )
    max_eta_minutes = serializers.IntegerField(min_value=1, required=False)
    exclude_allergens = serializers.ListField(
        child=serializers.CharField(), required=False, default=list
    )
    diet = serializers.CharField(required=False, allow_blank=True)
    expected_cart_version = serializers.IntegerField(min_value=1, required=False)


class OrderBudgetSerializer(serializers.Serializer):
    order_budget = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True,
        allow_null=True,
    )
    expected_cart_version = serializers.IntegerField(min_value=1, required=False)
