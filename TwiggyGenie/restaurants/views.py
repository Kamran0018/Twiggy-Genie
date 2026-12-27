from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from accounts.constants import CITY_CHOICES, DIET_CHOICES
from accounts.models import UserProfile
from commerce.catalogue import get_menu, search_restaurants
from commerce.errors import CommerceError
from .models import Restaurant


def _parse_decimal(raw: str | None) -> Decimal | None:
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def _parse_int(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def restaurant_list(request):
    query = request.GET.get('q', '').strip()
    city = request.GET.get('city', '').strip()
    cuisine = request.GET.get('cuisine', '').strip()
    diet = request.GET.get('diet', '').strip()
    max_price = _parse_decimal(request.GET.get('max_price'))
    min_rating = _parse_decimal(request.GET.get('min_rating'))
    min_spice = _parse_int(request.GET.get('min_spice'))
    max_eta = _parse_int(request.GET.get('max_eta'))

    error_message = None
    personalized = False

    if request.user.is_authenticated:
        personalized = True
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        try:
            data = search_restaurants(
                profile,
                city=city or None,
                cuisine=cuisine or None,
                query=query or None,
                diet=diet or None,
                min_rating=min_rating,
                max_price=max_price,
                min_spice=min_spice,
                max_eta_minutes=max_eta,
                limit=50,
            )
            items = data['restaurants']
        except CommerceError as exc:
            error_message = exc.message
            items = []
        paginator = Paginator(items, 12)
        page_obj = paginator.get_page(request.GET.get('page'))
    else:
        queryset = Restaurant.objects.all().order_by('id')
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query) | Q(cuisine__icontains=query) | Q(dishes__name__icontains=query)
            ).distinct()
        if city:
            queryset = queryset.filter(city=city)
        if cuisine:
            queryset = queryset.filter(cuisine__icontains=cuisine)
        if min_rating is not None:
            queryset = queryset.filter(rating__gte=min_rating)
        paginator = Paginator(queryset, 12)
        page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'restaurants/list.html',
        {
            'page_obj': page_obj,
            'personalized': personalized,
            'error_message': error_message,
            'query': query,
            'selected_city': city,
            'cuisine': cuisine,
            'selected_diet': diet,
            'max_price': request.GET.get('max_price', ''),
            'min_rating': request.GET.get('min_rating', ''),
            'min_spice': request.GET.get('min_spice', ''),
            'max_eta': request.GET.get('max_eta', ''),
            'cities': [c[0] for c in CITY_CHOICES],
            'diets': DIET_CHOICES,
        },
    )


def restaurant_menu(request, restaurant_id: str):
    restaurant = get_object_or_404(Restaurant, pk=restaurant_id)
    error_message = None
    personalized = False

    if request.user.is_authenticated:
        personalized = True
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        try:
            data = get_menu(profile, restaurant_id, limit=50)
            dishes = data['dishes']
        except CommerceError as exc:
            error_message = exc.message
            dishes = []
    else:
        dishes = restaurant.dishes.all().order_by('id')

    return render(
        request,
        'restaurants/menu.html',
        {
            'restaurant': restaurant,
            'dishes': dishes,
            'personalized': personalized,
            'error_message': error_message,
        },
    )
