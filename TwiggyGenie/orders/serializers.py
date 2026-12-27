from rest_framework import serializers


class HighValueConfirmSerializer(serializers.Serializer):
    high_value_confirmation_id = serializers.CharField(required=True, max_length=128)


class PlaceOrderSerializer(serializers.Serializer):
    confirmation_id = serializers.CharField(required=True, max_length=128)


class CancelOrderSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default='', max_length=255)
