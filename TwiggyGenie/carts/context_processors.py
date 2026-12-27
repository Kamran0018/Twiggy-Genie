from django.db.models import Sum

from .models import Cart, CartItem


def cart_item_count(request):
    if not request.user.is_authenticated:
        return {'cart_item_count': 0}
    total = (
        CartItem.objects.filter(cart__user=request.user, cart__status=Cart.STATUS_ACTIVE)
        .aggregate(total=Sum('quantity'))
        .get('total')
    )
    return {'cart_item_count': total or 0}
