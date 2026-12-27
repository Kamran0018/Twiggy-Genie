from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from commerce.errors import CommerceError
from .services import (
    add_to_cart,
    clear_cart,
    remove_from_cart,
    set_order_budget,
    update_cart_item,
    view_cart,
)


@login_required
def cart_page(request):
    cart_data = view_cart(request.user)
    return render(request, 'carts/cart.html', {'cart': cart_data})


@login_required
@require_POST
def cart_add_view(request, dish_id: str):
    quantity = int(request.POST.get('quantity', 1) or 1)
    try:
        add_to_cart(request.user, dish_id, quantity)
        messages.success(request, 'Item added to your cart.')
    except CommerceError as exc:
        messages.error(request, exc.message)
    return redirect(request.META.get('HTTP_REFERER') or 'cart_page')


@login_required
@require_POST
def cart_update_view(request, dish_id: str):
    try:
        quantity = int(request.POST.get('quantity', 1))
        update_cart_item(request.user, dish_id, quantity)
        messages.success(request, 'Cart updated.')
    except (ValueError, TypeError):
        messages.error(request, 'Quantity must be a valid integer.')
    except CommerceError as exc:
        messages.error(request, exc.message)
    return redirect('cart_page')


@login_required
@require_POST
def cart_remove_view(request, dish_id: str):
    try:
        remove_from_cart(request.user, dish_id)
        messages.info(request, 'Item removed from cart.')
    except CommerceError as exc:
        messages.error(request, exc.message)
    return redirect('cart_page')


@login_required
@require_POST
def cart_clear_view(request):
    clear_cart(request.user)
    messages.info(request, 'Cart cleared.')
    return redirect('cart_page')


@login_required
@require_POST
def cart_budget_view(request):
    if request.POST.get('action') == 'reset':
        try:
            set_order_budget(request.user, None)
            messages.info(request, 'Order budget reset to profile default.')
        except CommerceError as exc:
            messages.error(request, exc.message)
        return redirect('cart_page')

    raw = request.POST.get('order_budget', '').strip()
    try:
        set_order_budget(request.user, raw)
        messages.success(request, 'Order budget updated.')
    except CommerceError as exc:
        messages.error(request, exc.message)
    return redirect('cart_page')
