from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from accounts.models import UserProfile
from commerce.catalogue import get_menu, search_restaurants
from commerce.errors import CommerceError
from .serializers import BaseFilterQuerySerializer, RestaurantSearchQuerySerializer


class RestaurantSearchAPIView(APIView):
    """GET /api/restaurants — authenticated search enforcing user profile policy."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = RestaurantSearchQuerySerializer(data=request.query_params)
        if not serializer.is_valid():
            return Response(
                {
                    'code': 'INVALID_INPUT',
                    'message': 'Invalid search parameters.',
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        params = serializer.validated_data
        try:
            data = search_restaurants(
                profile,
                city=params.get('city') or None,
                cuisine=params.get('cuisine') or None,
                query=params.get('query') or None,
                restaurant_name=params.get('restaurant_name') or None,
                diet=params.get('diet') or None,
                exclude_allergens=params.get('exclude_allergens') or None,
                min_rating=params.get('min_rating'),
                min_dish_rating=params.get('min_dish_rating'),
                max_price=params.get('max_price'),
                max_total=params.get('max_total'),
                quantity=params.get('quantity', 1),
                min_spice=params.get('min_spice'),
                max_spice=params.get('max_spice'),
                max_eta_minutes=params.get('max_eta_minutes'),
                limit=params.get('limit', 10),
                cursor=params.get('cursor') or None,
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)

        return Response(data, status=status.HTTP_200_OK)


class RestaurantMenuAPIView(APIView):
    """GET /api/restaurants/<restaurant_id>/menu — authenticated filtered menu."""

    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, restaurant_id: str):
        serializer = BaseFilterQuerySerializer(data=request.query_params)
        if not serializer.is_valid():
            return Response(
                {
                    'code': 'INVALID_INPUT',
                    'message': 'Invalid menu filter parameters.',
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        params = serializer.validated_data
        try:
            data = get_menu(
                profile,
                restaurant_id,
                query=params.get('query') or None,
                diet=params.get('diet') or None,
                exclude_allergens=params.get('exclude_allergens') or None,
                min_dish_rating=params.get('min_dish_rating'),
                max_price=params.get('max_price'),
                max_total=params.get('max_total'),
                quantity=params.get('quantity', 1),
                min_spice=params.get('min_spice'),
                max_spice=params.get('max_spice'),
                max_eta_minutes=params.get('max_eta_minutes'),
                limit=params.get('limit', 10),
                cursor=params.get('cursor') or None,
            )
        except CommerceError as exc:
            return Response(exc.to_dict(), status=exc.http_status)

        return Response(data, status=status.HTTP_200_OK)
