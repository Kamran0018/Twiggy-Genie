from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from commerce.errors import CommerceError
from .serializers import (
    AddCartItemSerializer,
    CartConstraintsSerializer,
    OrderBudgetSerializer,
    SwapCartItemSerializer,
    UpdateCartItemSerializer,
)
from .services import (
    add_to_cart,
    clear_cart,
    remove_from_cart,
    set_order_budget,
    swap_cart_item,
    tighten_cart_constraints,
    update_cart_item,
    view_cart,
)


def _invalid(errors):
    return Response(
        {'code': 'INVALID_INPUT', 'message': 'Invalid cart request.', 'details': errors},
        status=status.HTTP_400_BAD_REQUEST,
    )


class CartAPIView(APIView):
    """GET /api/cart, DELETE /api/cart"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(view_cart(request.user), status=status.HTTP_200_OK)

    def delete(self, request):
        expected = request.query_params.get('expected_cart_version')
        try:
            data = clear_cart(request.user, expected_cart_version=int(expected) if expected else None)
        except (ValueError, TypeError):
            return _invalid({'expected_cart_version': 'Must be an integer.'})
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class CartItemsAPIView(APIView):
    """POST /api/cart/items"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = AddCartItemSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        d = serializer.validated_data
        try:
            data = add_to_cart(
                request.user,
                d['dish_id'],
                d.get('quantity', 1),
                max_total=d.get('max_total'),
                max_eta_minutes=d.get('max_eta_minutes'),
                exclude_allergens=d.get('exclude_allergens') or None,
                diet=d.get('diet') or None,
                expected_cart_version=d.get('expected_cart_version'),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class CartItemDetailAPIView(APIView):
    """PATCH /api/cart/items/<dish_id>, DELETE /api/cart/items/<dish_id>"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, dish_id: str):
        serializer = UpdateCartItemSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        d = serializer.validated_data
        try:
            data = update_cart_item(
                request.user,
                dish_id,
                d['quantity'],
                expected_cart_version=d.get('expected_cart_version'),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)

    def delete(self, request, dish_id: str):
        expected = request.query_params.get('expected_cart_version')
        try:
            data = remove_from_cart(
                request.user,
                dish_id,
                expected_cart_version=int(expected) if expected else None,
            )
        except (ValueError, TypeError):
            return _invalid({'expected_cart_version': 'Must be an integer.'})
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class CartSwapAPIView(APIView):
    """POST /api/cart/swap"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = SwapCartItemSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        d = serializer.validated_data
        try:
            data = swap_cart_item(
                request.user,
                d['old_dish_id'],
                d['new_dish_id'],
                quantity=d.get('quantity'),
                expected_cart_version=d.get('expected_cart_version'),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class CartConstraintsAPIView(APIView):
    """POST /api/cart/constraints"""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CartConstraintsSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        d = serializer.validated_data
        try:
            data = tighten_cart_constraints(
                request.user,
                max_total=d.get('max_total'),
                max_eta_minutes=d.get('max_eta_minutes'),
                exclude_allergens=d.get('exclude_allergens') or None,
                diet=d.get('diet') or None,
                expected_cart_version=d.get('expected_cart_version'),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)


class CartBudgetAPIView(APIView):
    """PATCH /api/cart/budget — explicitly set or reset (null) the order-specific budget."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        serializer = OrderBudgetSerializer(data=request.data)
        if not serializer.is_valid():
            return _invalid(serializer.errors)
        d = serializer.validated_data
        try:
            data = set_order_budget(
                request.user,
                d['order_budget'],
                expected_cart_version=d.get('expected_cart_version'),
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)
        return Response(data, status=status.HTTP_200_OK)
