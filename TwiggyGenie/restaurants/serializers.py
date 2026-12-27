from decimal import Decimal

from rest_framework import serializers


class BaseFilterQuerySerializer(serializers.Serializer):
    query = serializers.CharField(required=False, allow_blank=True)
    diet = serializers.CharField(required=False, allow_blank=True)
    exclude_allergens = serializers.CharField(required=False, allow_blank=True)
    min_dish_rating = serializers.DecimalField(
        max_digits=3, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('5'), required=False
    )
    max_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'), required=False
    )
    max_total = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'), required=False
    )
    quantity = serializers.IntegerField(min_value=1, max_value=50, required=False, default=1)
    min_spice = serializers.IntegerField(min_value=0, max_value=5, required=False)
    max_spice = serializers.IntegerField(min_value=0, max_value=5, required=False)
    max_eta_minutes = serializers.IntegerField(min_value=1, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=50, required=False, default=10)
    cursor = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        min_spice = attrs.get('min_spice')
        max_spice = attrs.get('max_spice')
        if min_spice is not None and max_spice is not None and min_spice > max_spice:
            raise serializers.ValidationError({'min_spice': 'min_spice cannot be greater than max_spice.'})

        raw_allergens = attrs.get('exclude_allergens')
        if raw_allergens:
            attrs['exclude_allergens'] = [a.strip() for a in raw_allergens.split(',') if a.strip()]
        else:
            attrs['exclude_allergens'] = []
        return attrs


class RestaurantSearchQuerySerializer(BaseFilterQuerySerializer):
    city = serializers.CharField(required=False, allow_blank=True)
    cuisine = serializers.CharField(required=False, allow_blank=True)
    restaurant_name = serializers.CharField(required=False, allow_blank=True)
    min_rating = serializers.DecimalField(
        max_digits=3, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('5'), required=False
    )
