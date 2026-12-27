import logging
from django.http import StreamingHttpResponse
from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

logger = logging.getLogger(__name__)

from .errors import AgentError
from .models import AgentConversation
from .serializers import ApprovalRequestSerializer, ChatRequestSerializer
from .services import (
    approve_pending_action,
    clear_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    process_chat_message,
    stream_chat_message,
)


class AgentChatAPIView(APIView):
    """POST /api/agent/chat — authenticated LangGraph agent turn."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'agent_chat'

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'code': 'INVALID_INPUT', 'message': 'Invalid chat request.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        d = serializer.validated_data
        try:
            data = process_chat_message(
                request.user,
                d['message'],
                conversation_id=str(d['conversation_id']) if d.get('conversation_id') else None,
            )
        except AgentError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        except Exception:
            logger.exception('agent_chat_unhandled_error user_id=%s', request.user.id)
            return Response(
                {'code': 'INTERNAL_ERROR', 'message': 'Something went wrong while processing your request. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(data, status=status.HTTP_200_OK)


class AgentChatStreamAPIView(APIView):
    """POST /api/agent/chat/stream — authenticated SSE progressive chat stream."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'sse_stream'

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'code': 'INVALID_INPUT', 'message': 'Invalid chat request.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        d = serializer.validated_data
        stream = stream_chat_message(
            request.user,
            d['message'],
            conversation_id=str(d['conversation_id']) if d.get('conversation_id') else None,
        )
        response = StreamingHttpResponse(stream, content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache, no-transform'
        response['X-Accel-Buffering'] = 'no'
        return response


class AgentApproveAPIView(APIView):
    """POST /api/agent/approve — deterministic user approval/rejection gate."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ApprovalRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'code': 'INVALID_INPUT', 'message': 'Invalid approval request.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        d = serializer.validated_data
        try:
            data = approve_pending_action(
                request.user,
                str(d['approval_id']),
                d['decision'],
            )
        except AgentError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        except Exception:
            logger.exception('agent_approve_unhandled_error user_id=%s', request.user.id)
            return Response(
                {'code': 'INTERNAL_ERROR', 'message': 'Something went wrong while executing this action. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(data, status=status.HTTP_200_OK)


class ConversationListAPIView(APIView):
    """GET/DELETE /api/agent/conversations — list or clear authenticated user's conversations."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({'conversations': list_conversations(request.user)}, status=status.HTTP_200_OK)

    def delete(self, request):
        AgentConversation.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConversationDetailAPIView(APIView):
    """GET/DELETE /api/agent/conversations/<conversation_id>"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, conversation_id: str):
        try:
            data = get_conversation(request.user, conversation_id)
        except AgentError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)

    def delete(self, request, conversation_id: str):
        try:
            delete_conversation(request.user, conversation_id)
        except AgentError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConversationClearAPIView(APIView):
    """POST /api/agent/conversations/<conversation_id>/clear — clear only this conversation."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, conversation_id: str):
        try:
            data = clear_conversation(request.user, conversation_id)
        except AgentError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)
