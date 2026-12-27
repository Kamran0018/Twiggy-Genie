from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from commerce.errors import CommerceError
from .services import (
    cancel_order,
    confirm_high_value,
    get_order,
    list_orders,
    place_order,
    preview_order,
)


@login_required
def checkout_view(request):
    preview = None
    error_message = None
    try:
        preview = preview_order(request.user)
    except CommerceError as exc:
        error_message = exc.message
    return render(
        request,
        'orders/checkout.html',
        {'preview': preview, 'error_message': error_message},
    )


@login_required
@require_POST
def checkout_high_value_view(request):
    challenge_id = request.POST.get('high_value_confirmation_id', '')
    try:
        preview = confirm_high_value(request.user, challenge_id)
        return render(request, 'orders/checkout.html', {'preview': preview, 'error_message': None})
    except CommerceError as exc:
        messages.error(request, exc.message)
        return redirect('checkout')


@login_required
@require_POST
def checkout_place_view(request):
    confirmation_id = request.POST.get('confirmation_id', '')
    try:
        order = place_order(request.user, confirmation_id)
        messages.success(request, f'Order {order["order_reference"]} placed successfully!')
        return redirect('order_detail', order_id=order['order_id'])
    except CommerceError as exc:
        messages.error(request, exc.message)
        return redirect('checkout')


@login_required
def order_list_view(request):
    data = list_orders(request.user, limit=50, offset=0)
    return render(request, 'orders/list.html', {'orders': data['orders']})


@login_required
def order_detail_view(request, order_id: str):
    try:
        order = get_order(request.user, order_id)
    except CommerceError as exc:
        messages.error(request, exc.message)
        return redirect('order_list')
    return render(request, 'orders/detail.html', {'order': order})


@login_required
@require_POST
def order_cancel_view(request, order_id: str):
    reason = request.POST.get('reason', '')
    try:
        cancel_order(request.user, order_id, reason=reason)
        messages.info(request, 'Order cancelled.')
    except CommerceError as exc:
        messages.error(request, exc.message)
    return redirect('order_detail', order_id=order_id)
