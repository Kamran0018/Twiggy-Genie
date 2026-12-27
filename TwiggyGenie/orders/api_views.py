import json
import time
from datetime import datetime, timedelta

from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from commerce.errors import CommerceError
from .serializers import CancelOrderSerializer, HighValueConfirmSerializer, PlaceOrderSerializer
from .services import (
    cancel_order,
    confirm_high_value,
    get_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)


def _invalid(errors):
    return Response(
        {'code': 'INVALID_INPUT', 'message': 'Invalid order request.', 'details': errors},
        status=status.HTTP_400_BAD_REQUEST,
    )


class OrderPreviewAPIView(APIView):
    """POST /api/orders/preview"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            data = preview_order(request.user)
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class OrderHighValueConfirmAPIView(APIView):
    """POST /api/orders/high-value-confirmation"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = HighValueConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        try:
            data = confirm_high_value(
                request.user,
                serializer.validated_data['high_value_confirmation_id'],
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class OrderPlaceAPIView(APIView):
    """POST /api/orders/place"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = PlaceOrderSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        try:
            data = place_order(
                request.user,
                serializer.validated_data['confirmation_id'],
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_201_CREATED)


class OrderListAPIView(APIView):
    """GET /api/orders"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            limit = max(1, min(int(request.query_params.get('limit', 20)), 50))
            offset = max(0, int(request.query_params.get('offset', 0)))
        except ValueError:
            return _invalid({'pagination': 'limit and offset must be integers.'})
        return Response(list_orders(request.user, limit=limit, offset=offset), status=status.HTTP_200_OK)


class OrderDetailAPIView(APIView):
    """GET /api/orders/<order_id>"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id: str):
        try:
            data = get_order(request.user, order_id)
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class OrderTrackAPIView(APIView):
    """GET /api/orders/<order_id>/track"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id: str):
        try:
            data = track_order(request.user, order_id)
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class OrderCancelAPIView(APIView):
    """POST /api/orders/<order_id>/cancel"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, order_id: str):
        serializer = CancelOrderSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        try:
            data = cancel_order(
                request.user,
                order_id,
                reason=serializer.validated_data.get('reason', ''),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


_TERMINAL_ORDER_STATUSES = {'DELIVERED', 'CANCELLED'}


def _sse(event: str, data: dict) -> str:
    return f'event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n'


def _enrich_tracking_payload(order_data: dict) -> dict:
    payload = dict(order_data)
    status_val = payload.get('status', '')
    eta_minutes = int(payload.get('eta_minutes') or 0)
    remaining_seconds = 0
    eta_target_iso = None
    if status_val not in _TERMINAL_ORDER_STATUSES and payload.get('created_at'):
        try:
            created_dt = datetime.fromisoformat(payload['created_at'])
            target_dt = created_dt + timedelta(minutes=eta_minutes)
            eta_target_iso = target_dt.isoformat()
            remaining_seconds = max(0, int((target_dt - timezone.now()).total_seconds()))
        except ValueError:
            remaining_seconds = 0
    payload['remaining_seconds'] = remaining_seconds
    payload['eta_target_at'] = eta_target_iso
    payload['server_time'] = timezone.now().isoformat()
    payload['is_terminal'] = status_val in _TERMINAL_ORDER_STATUSES
    return payload


class OrderStreamAPIView(APIView):
    """GET /api/orders/<order_id>/stream — authenticated, bounded SSE stream for one order."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'sse_stream'

    def get(self, request, order_id: str):
        try:
            initial = track_order(request.user, order_id)
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)

        try:
            interval = max(1, min(int(request.query_params.get('interval', 2)), 10))
            max_seconds = max(1, min(int(request.query_params.get('max_seconds', 25)), 60))
        except ValueError:
            return _invalid({'stream': 'interval and max_seconds must be integers.'})
        once = request.query_params.get('once', '').lower() in ('1', 'true', 'yes')
        user = request.user
        resolved_id = initial['order_id']

        def event_stream():
            yield 'retry: 3000\n\n'
            deadline = time.monotonic() + max_seconds
            last_sig = None
            current = initial
            while True:
                sig = (current['status'], current['updated_at'], len(current.get('status_history') or []))
                if sig != last_sig:
                    last_sig = sig
                    enriched = _enrich_tracking_payload(current)
                    yield _sse('status', enriched)
                    if enriched['is_terminal']:
                        yield _sse('complete', {'order_id': resolved_id, 'status': enriched['status']})
                        return
                else:
                    yield ': keepalive\n\n'

                if once or time.monotonic() >= deadline:
                    return
                time.sleep(interval)
                try:
                    current = track_order(user, resolved_id)
                except CommerceError:
                    yield _sse('error', {'code': 'ORDER_NOT_FOUND', 'message': 'Order is no longer accessible.'})
                    return

        response = StreamingHttpResponse(event_stream(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache, no-transform'
        response['X-Accel-Buffering'] = 'no'
        return response


class OrderListStreamAPIView(APIView):
    """GET /api/orders/stream — authenticated, bounded multi-order SSE stream for request.user."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'sse_stream'

    def get(self, request):
        try:
            interval = max(1, min(int(request.query_params.get('interval', 3)), 10))
            max_seconds = max(1, min(int(request.query_params.get('max_seconds', 25)), 60))
        except ValueError:
            return _invalid({'stream': 'interval and max_seconds must be integers.'})
        once = request.query_params.get('once', '').lower() in ('1', 'true', 'yes')
        user = request.user

        def event_stream():
            yield 'retry: 3000\n\n'
            deadline = time.monotonic() + max_seconds
            last_sig = None
            while True:
                data = list_orders(user, limit=25, offset=0)
                orders = [_enrich_tracking_payload(o) for o in data.get('orders') or []]
                sig = tuple((o['order_id'], o['status'], o['updated_at']) for o in orders)
                if sig != last_sig:
                    last_sig = sig
                    yield _sse('orders', {'orders': orders, 'server_time': timezone.now().isoformat()})
                else:
                    yield ': keepalive\n\n'

                if once or time.monotonic() >= deadline:
                    return
                if orders and all(o['is_terminal'] for o in orders):
                    yield _sse('complete', {'all_terminal': True})
                    return
                time.sleep(interval)

        response = StreamingHttpResponse(event_stream(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache, no-transform'
        response['X-Accel-Buffering'] = 'no'
        return response
