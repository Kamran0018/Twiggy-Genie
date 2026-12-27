from rest_framework import serializers


class ChatRequestSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(required=False, allow_null=True)
    message = serializers.CharField(required=True, max_length=2000)


class ApprovalRequestSerializer(serializers.Serializer):
    approval_id = serializers.UUIDField(required=True)
    decision = serializers.ChoiceField(choices=['approve', 'reject'], required=True)
