"""Application-layer chat & deterministic approval services for the AI agent."""

import asyncio
import json
import re
from datetime import timedelta
from typing import Any, Iterator

from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import UserProfile
from commerce.safety import sanitize_untrusted_text, wrap_untrusted_data
from .errors import AgentError
from .graph import build_agent_graph
from .llm import create_chat_model
from .mcp_client import call_mcp_tool, discover_mcp_tools
from .models import AgentConversation, AgentMessage, PendingApproval
from .nodes import _fmt_inr, sanitize_text
from .prompts import SYSTEM_PROMPT
from .schemas import PlannedAction
from .tool_adapter import redact_args

MAX_MESSAGE_LENGTH = 2000
_CONFIRM_WORDS = re.compile(
    r'^(?:'
    r'(?:yes|y|yeah|yep|sure|ok|okay|haan|ha|ji)(?:[,!\s]+(?:please|add\s+it(?:\s+please)?|add\s+this(?:\s+please)?|confirm(?:\s+it)?|go\s+ahead|kar\s*do|place\s+order))?'
    r'|confirm(?:\s+order|\s+it)?'
    r'|add\s+(?:it|this)(?:\s+please)?'
    r'|place\s+order'
    r'|kar\s*do'
    r'|approve'
    r')[.!?\s]*$',
    re.IGNORECASE,
)
_REJECT_WORDS = re.compile(
    r'^(?:no|n|nope|reject|cancel|nahi|mat\s+karo)(?:[,!\s]+(?:thanks|thank\s+you))?[.!?\s]*$',
    re.IGNORECASE,
)


def _mint_internal_bearer_token(user) -> str:
    """Create a short-lived server-side JWT for MCP wire calls (never sent to LLM)."""
    token = AccessToken.for_user(user)
    token.set_exp(lifetime=timedelta(minutes=5))
    return str(token)


async def _default_intent_planner(
    message: str,
    history: list[dict],
    discovered_tools: list[str],
    user_profile: dict[str, Any] | None = None,
    last_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Use Groq ChatGroq structured output to plan a single action."""
    llm = create_chat_model(temperature=0.0)
    structured_llm = llm.with_structured_output(PlannedAction)
    profile_note = ''
    if user_profile:
        profile_note = (
            f'\nUser profile defaults (use unless overridden): '
            f'city={user_profile.get("city")}, '
            f'diet={user_profile.get("diet")}, '
            f'allergens={user_profile.get("allergens")}, '
            f'default_budget=INR {user_profile.get("default_budget")}.'
        )
    context_note = ''
    if last_context:
        context_note = '\n' + wrap_untrusted_data('last_context', json.dumps(last_context, ensure_ascii=False))
    prompt_messages = [
        ('system', SYSTEM_PROMPT + profile_note + context_note + f'\nAvailable tools: {", ".join(discovered_tools)}'),
    ]
    for msg in history[-6:]:
        prompt_messages.append((msg['role'], sanitize_untrusted_text(msg['content'])))
    prompt_messages.append(('user', sanitize_untrusted_text(message)))
    planned: PlannedAction = await structured_llm.ainvoke(prompt_messages)
    return planned.model_dump()


def _extract_context_updates(tool_name: str | None, result: dict | None, existing: dict) -> dict:
    """Persist grounded restaurant/dish/order IDs from actual MCP tool results (never secrets)."""
    ctx = dict(existing or {})
    if not tool_name or not isinstance(result, dict) or not result.get('ok'):
        return ctx
    data = result.get('data') or {}

    if tool_name == 'search_restaurants':
        rests = data.get('restaurants') or []
        ctx['last_restaurants'] = [
            {
                'id': r.get('id'),
                'name': sanitize_text(r.get('name')),
                'cuisine': sanitize_text(r.get('cuisine')),
                'city': sanitize_text(r.get('city')),
                'rating': r.get('rating'),
                'is_open': r.get('is_open', True),
                'distance_km': r.get('distance_km'),
            }
            for r in rests[:10]
            if r.get('id')
        ]
        if rests and rests[0].get('id'):
            ctx['last_restaurant_id'] = rests[0]['id']
        dishes_acc: list[dict[str, Any]] = []
        for r in rests[:5]:
            for d in (r.get('matched_dishes') or [])[:6]:
                if d.get('id'):
                    dishes_acc.append({
                        'id': d['id'],
                        'name': sanitize_text(d.get('name')),
                        'price': d.get('price'),
                        'veg_type': d.get('veg_type') or '',
                        'rating': d.get('rating'),
                        'eta_minutes': d.get('eta_minutes'),
                        'restaurant_id': r.get('id'),
                        'restaurant_name': sanitize_text(r.get('name')),
                    })
        if dishes_acc:
            ctx['last_dishes'] = dishes_acc[:25]
        elif 'restaurants' in data and not rests:
            ctx.pop('last_dishes', None)
            ctx.pop('last_restaurant_id', None)
            ctx.pop('recommendations', None)
    elif tool_name == 'get_menu':
        if data.get('restaurant_id'):
            ctx['last_restaurant_id'] = data['restaurant_id']
        dishes = data.get('dishes') or []
        ctx['last_dishes'] = [
            {
                'id': d.get('id'),
                'name': sanitize_text(d.get('name')),
                'price': d.get('price'),
                'veg_type': d.get('veg_type') or '',
                'rating': d.get('rating'),
                'eta_minutes': d.get('eta_minutes'),
                'restaurant_id': data.get('restaurant_id'),
                'restaurant_name': sanitize_text(data.get('restaurant_name', '')),
            }
            for d in dishes[:20]
            if d.get('id')
        ]
    elif tool_name in ('add_to_cart', 'view_cart', 'update_cart_item', 'swap_cart_item'):
        if data.get('restaurant_id'):
            ctx['last_restaurant_id'] = data['restaurant_id']
        items = data.get('items') or []
        if items:
            ctx['last_dish_id'] = items[-1].get('dish_id')
        ctx['cart_summary'] = {
            'total': data.get('total', 0),
            'item_count': len(items),
            'restaurant_id': data.get('restaurant_id'),
        }
    elif tool_name in ('place_order', 'track_order', 'cancel_order'):
        if data.get('order_id'):
            ctx['last_order_id'] = data['order_id']
    elif tool_name == 'list_orders':
        orders = data.get('orders') or []
        if orders and orders[0].get('order_id'):
            ctx['last_order_id'] = orders[0]['order_id']

    return ctx


def _get_or_create_conversation(user, conversation_id: str | None) -> AgentConversation:
    if not conversation_id:
        return AgentConversation.objects.create(user=user)
    try:
        return AgentConversation.objects.get(pk=conversation_id, user=user)
    except (AgentConversation.DoesNotExist, ValueError) as exc:
        raise AgentError('CONVERSATION_NOT_FOUND', 'Conversation not found.', http_status=404) from exc


def list_conversations(user) -> list[dict[str, Any]]:
    convs = AgentConversation.objects.filter(user=user).order_by('-updated_at')[:50]
    return [
        {
            'conversation_id': str(c.id),
            'title': sanitize_text(c.title) or 'New conversation',
            'last_context': c.last_context or {},
            'created_at': c.created_at.isoformat(),
            'updated_at': c.updated_at.isoformat(),
        }
        for c in convs
    ]


def get_conversation(user, conversation_id: str) -> dict[str, Any]:
    conv = _get_or_create_conversation(user, conversation_id)
    messages = [
        {
            'id': str(m.id),
            'role': m.role,
            'content': sanitize_text(m.content),
            'tool_trace': m.tool_trace,
            'created_at': m.created_at.isoformat(),
        }
        for m in conv.messages.order_by('created_at', 'id')
    ]
    return {
        'conversation_id': str(conv.id),
        'title': sanitize_text(conv.title) or 'New conversation',
        'last_context': conv.last_context or {},
        'messages': messages,
        'created_at': conv.created_at.isoformat(),
        'updated_at': conv.updated_at.isoformat(),
    }


def delete_conversation(user, conversation_id: str) -> None:
    conv = _get_or_create_conversation(user, conversation_id)
    conv.delete()


def clear_conversation(user, conversation_id: str) -> dict[str, Any]:
    """Clear messages, pending approvals, and grounded context for ONE conversation."""
    conv = _get_or_create_conversation(user, conversation_id)
    conv.messages.all().delete()
    conv.pending_approvals.filter(status=PendingApproval.STATUS_PENDING).update(
        status=PendingApproval.STATUS_EXPIRED,
        resolved_at=timezone.now(),
    )
    conv.last_context = {}
    conv.title = ''
    conv.save(update_fields=['last_context', 'title', 'updated_at'])
    return {'conversation_id': str(conv.id), 'cleared': True}


def process_chat_message(
    user,
    message: str,
    conversation_id: str | None = None,
    *,
    tool_caller=None,
    intent_planner=None,
    discovered_tools: list[str] | None = None,
) -> dict[str, Any]:
    """Run one turn of the LangGraph agent for an authenticated user."""
    text = sanitize_text(message).strip()
    if not text:
        raise AgentError('INVALID_INPUT', 'Message cannot be empty.', http_status=400)
    if len(text) > MAX_MESSAGE_LENGTH:
        raise AgentError(
            'INVALID_INPUT',
            f'Message exceeds maximum length of {MAX_MESSAGE_LENGTH} characters.',
            http_status=400,
        )

    conv = _get_or_create_conversation(user, conversation_id)
    if not conv.title:
        conv.title = text[:80]
        conv.save(update_fields=['title', 'updated_at'])

    # If a PendingApproval is already waiting and the user explicitly confirms/rejects in text,
    # execute it deterministically rather than creating a duplicate PendingApproval.
    active_pending = (
        PendingApproval.objects.filter(user=user, conversation=conv, status=PendingApproval.STATUS_PENDING)
        .order_by('-created_at')
        .first()
    )
    if active_pending is not None:
        if _CONFIRM_WORDS.match(text):
            AgentMessage.objects.create(conversation=conv, role=AgentMessage.ROLE_USER, content=text)
            app_res = approve_pending_action(
                user, str(active_pending.id), 'approve', tool_caller=tool_caller
            )
            msg = sanitize_text(app_res.get('response') or 'Done.')
            AgentMessage.objects.create(
                conversation=conv,
                role=AgentMessage.ROLE_ASSISTANT,
                content=msg,
                tool_trace=app_res.get('tool_trace') or [],
            )
            conv.refresh_from_db()
            return {
                'conversation_id': str(conv.id),
                'response': msg,
                'status': app_res.get('status', 'completed'),
                'tool_trace': app_res.get('tool_trace') or [],
                'pending_approval': app_res.get('pending_approval'),
                'last_context': conv.last_context or {},
                'cards': None,
            }
        if _REJECT_WORDS.match(text):
            AgentMessage.objects.create(conversation=conv, role=AgentMessage.ROLE_USER, content=text)
            app_res = approve_pending_action(
                user, str(active_pending.id), 'reject', tool_caller=tool_caller
            )
            msg = sanitize_text(app_res.get('response') or 'Action cancelled.')
            AgentMessage.objects.create(
                conversation=conv,
                role=AgentMessage.ROLE_ASSISTANT,
                content=msg,
                tool_trace=[],
            )
            conv.refresh_from_db()
            return {
                'conversation_id': str(conv.id),
                'response': msg,
                'status': 'completed',
                'tool_trace': [],
                'pending_approval': None,
                'last_context': conv.last_context or {},
                'cards': None,
            }

    # Limit history sent to the LLM to the 10 most recent turns.
    history = [
        {'role': m.role, 'content': sanitize_text(m.content)}
        for m in conv.messages.order_by('-created_at', '-id')[:10]
    ]
    history.reverse()
    AgentMessage.objects.create(conversation=conv, role=AgentMessage.ROLE_USER, content=text)

    bearer_token = _mint_internal_bearer_token(user)
    profile_obj, _ = UserProfile.objects.get_or_create(user=user)
    user_profile = {
        'city': profile_obj.city,
        'diet': profile_obj.diet,
        'allergens': list(profile_obj.allergens or []),
        'default_budget': str(profile_obj.default_budget) if profile_obj.default_budget else None,
    }
    saved_context = dict(conv.last_context or {})

    async def _run():
        tools_list = discovered_tools
        if tools_list is None:
            discovered = await discover_mcp_tools(bearer_token)
            tools_list = [t['name'] for t in discovered]

        async def _caller(name: str, args: dict[str, Any]):
            return await call_mcp_tool(bearer_token, name, args)

        async def _planner(msg: str, hist: list[dict], tools: list[str]):
            return await _default_intent_planner(
                msg, hist, tools, user_profile=user_profile, last_context=saved_context
            )

        graph = build_agent_graph(tool_caller or _caller, intent_planner or _planner)
        return await graph.ainvoke(
            {
                'conversation_id': str(conv.id),
                'user_ref': str(user.id),
                'message': text,
                'messages': history,
                'discovered_tools': tools_list,
                'profile_preferences': user_profile,
                'current_intent': saved_context.get('current_intent'),
                'pending_question': saved_context.get('pending_question'),
                'expected_answer': saved_context.get('expected_answer'),
                'active_budget': saved_context.get('active_budget'),
                'explicit_city': saved_context.get('explicit_city'),
                'requested_food': saved_context.get('requested_food'),
                'requested_cuisine': saved_context.get('requested_cuisine'),
                'requested_diet': saved_context.get('requested_diet'),
                'pending_dish': saved_context.get('pending_dish'),
                'last_context': saved_context,
                'recommendations': [],
                'cards': None,
                'pending_approval': None,
                'latest_tool_result': None,
                'response': '',
                'status': '',
                'error': None,
                'tool_trace': [],
                'tool_calls_count': 0,
                'max_tool_calls': 6,
            },
            config={'configurable': {'thread_id': f'{user.id}:{conv.id}'}},
        )

    final_state = asyncio.run(_run())

    pending_payload = None
    if final_state.get('status') == 'awaiting_approval' and final_state.get('pending_approval'):
        p = final_state['pending_approval']
        # Expire older pending approvals in this conversation so stale approvals cannot linger.
        PendingApproval.objects.filter(
            user=user, conversation=conv, status=PendingApproval.STATUS_PENDING
        ).update(status=PendingApproval.STATUS_EXPIRED, resolved_at=timezone.now())
        approval = PendingApproval.objects.create(
            user=user,
            conversation=conv,
            tool_name=p['tool_name'],
            arguments=p['arguments'],
            summary=sanitize_text(p['summary']),
            status=PendingApproval.STATUS_PENDING,
        )
        pending_payload = {
            'approval_id': str(approval.id),
            'tool_name': approval.tool_name,
            'arguments': redact_args(approval.arguments),
            'summary': approval.summary,
        }

    response_text = sanitize_text(final_state.get('response') or '')
    trace = final_state.get('tool_trace') or []
    planned = final_state.get('planned_action') or {}

    if final_state.get('last_context') is not None:
        conv.last_context = dict(final_state['last_context'])
    if final_state.get('latest_tool_result'):
        conv.last_context = _extract_context_updates(
            planned.get('tool_name'),
            final_state.get('latest_tool_result'),
            conv.last_context,
        )
    if final_state.get('recommendations'):
        conv.last_context = dict(conv.last_context or {})
        conv.last_context['recommendations'] = final_state['recommendations']
    conv.save(update_fields=['last_context', 'updated_at'])

    AgentMessage.objects.create(
        conversation=conv,
        role=AgentMessage.ROLE_ASSISTANT,
        content=response_text,
        tool_trace=trace,
    )

    cards = final_state.get('cards')
    # Only fall back to latest_tool_result for restaurant/menu cards when no explicit filtered response cleared them.
    if cards is None and final_state.get('status') != 'completed':
        latest_res = final_state.get('latest_tool_result') or {}
        if isinstance(latest_res, dict) and latest_res.get('ok'):
            ldata = latest_res.get('data') or {}
            if ldata.get('restaurants'):
                cards = {'mode': 'restaurants', 'restaurants': ldata['restaurants'][:5]}
            elif ldata.get('dishes'):
                cards = {
                    'mode': 'menu',
                    'restaurant_id': ldata.get('restaurant_id', ''),
                    'restaurant_name': sanitize_text(ldata.get('restaurant_name', '')),
                    'dishes': ldata['dishes'][:10],
                }

    return {
        'conversation_id': str(conv.id),
        'response': response_text,
        'status': final_state.get('status', 'completed'),
        'tool_trace': trace,
        'pending_approval': pending_payload,
        'last_context': conv.last_context or {},
        'cards': cards or None,
    }


def approve_pending_action(
    user,
    approval_id: str,
    decision: str,
    *,
    tool_caller=None,
) -> dict[str, Any]:
    """Deterministically execute or reject a pending approval for the owning user."""
    try:
        approval = PendingApproval.objects.select_related('conversation').get(pk=approval_id, user=user)
    except (PendingApproval.DoesNotExist, ValueError) as exc:
        raise AgentError('APPROVAL_NOT_FOUND', 'Pending approval not found.', http_status=404) from exc

    if approval.status != PendingApproval.STATUS_PENDING:
        raise AgentError(
            'STALE_APPROVAL',
            f'Approval is already {approval.status.lower()}.',
            http_status=409,
        )

    conv = approval.conversation
    if decision.lower() != 'approve':
        approval.status = PendingApproval.STATUS_REJECTED
        approval.resolved_at = timezone.now()
        approval.save(update_fields=['status', 'resolved_at'])
        ctx = dict(conv.last_context or {})
        ctx['pending_question'] = None
        ctx['expected_answer'] = None
        ctx['pending_dish'] = None
        conv.last_context = ctx
        conv.save(update_fields=['last_context', 'updated_at'])
        return {
            'conversation_id': str(approval.conversation_id),
            'status': 'rejected',
            'response': f'Cancelled pending action "{approval.tool_name}".',
            'tool_trace': [],
        }

    bearer_token = _mint_internal_bearer_token(user)
    extra_trace: list[dict[str, Any]] = []

    async def _exec():
        if approval.tool_name == 'add_to_cart_batch':
            last_res = {'ok': True, 'data': {}}
            for item in approval.arguments.get('items') or []:
                args = {'dish_id': item['dish_id'], 'quantity': item.get('quantity', 1)}
                last_res = (
                    await tool_caller('add_to_cart', args)
                    if tool_caller is not None
                    else await call_mcp_tool(bearer_token, 'add_to_cart', args)
                )
                if not (isinstance(last_res, dict) and last_res.get('ok')):
                    return last_res
            cart_res = (
                await tool_caller('view_cart', {})
                if tool_caller is not None
                else await call_mcp_tool(bearer_token, 'view_cart', {})
            )
            extra_trace.append({
                'tool': 'view_cart',
                'status': 'success' if (isinstance(cart_res, dict) and cart_res.get('ok')) else 'error',
                'input_summary': {},
                'output_summary': 'ok' if (isinstance(cart_res, dict) and cart_res.get('ok')) else 'error',
            })
            return cart_res if (isinstance(cart_res, dict) and cart_res.get('ok')) else last_res

        if approval.tool_name == 'add_to_cart':
            add_res = (
                await tool_caller('add_to_cart', approval.arguments)
                if tool_caller is not None
                else await call_mcp_tool(bearer_token, 'add_to_cart', approval.arguments)
            )
            if not (isinstance(add_res, dict) and add_res.get('ok')):
                return add_res
            # Verify cart via MCP view_cart after adding
            cart_res = (
                await tool_caller('view_cart', {})
                if tool_caller is not None
                else await call_mcp_tool(bearer_token, 'view_cart', {})
            )
            extra_trace.append({
                'tool': 'view_cart',
                'status': 'success' if (isinstance(cart_res, dict) and cart_res.get('ok')) else 'error',
                'input_summary': {},
                'output_summary': 'ok' if (isinstance(cart_res, dict) and cart_res.get('ok')) else 'error',
            })
            return cart_res if (isinstance(cart_res, dict) and cart_res.get('ok')) else add_res

        if approval.tool_name == 'place_order':
            args = dict(approval.arguments or {})
            if not args.get('confirmation_id'):
                prev_res = (
                    await tool_caller('preview_order', {})
                    if tool_caller is not None
                    else await call_mcp_tool(bearer_token, 'preview_order', {})
                )
                if not (isinstance(prev_res, dict) and prev_res.get('ok')):
                    return prev_res
                pdata = prev_res.get('data') or {}
                if pdata.get('requires_high_value_confirmation'):
                    return {'_high_value_challenge': pdata}
                args['confirmation_id'] = pdata.get('confirmation_id', '')
            return (
                await tool_caller('place_order', args)
                if tool_caller is not None
                else await call_mcp_tool(bearer_token, 'place_order', args)
            )

        if approval.tool_name == 'cancel_order':
            args = dict(approval.arguments or {})
            if not args.get('order_id'):
                orders_res = (
                    await tool_caller('list_orders', {'limit': 10})
                    if tool_caller is not None
                    else await call_mcp_tool(bearer_token, 'list_orders', {'limit': 10})
                )
                orders_list = ((orders_res.get('data') or {}).get('orders') or []) if isinstance(orders_res, dict) else []
                cancellable = [o for o in orders_list if o.get('status') in ('PLACED', 'ACCEPTED') and o.get('order_id')]
                if not cancellable:
                    if not orders_list:
                        return {
                            'ok': False,
                            'error': {'code': 'ORDER_NOT_FOUND', 'message': 'You do not have any orders to cancel.'},
                        }
                    return {
                        'ok': False,
                        'error': {'code': 'CANCELLATION_NOT_ALLOWED', 'message': 'None of your recent orders can be cancelled (only PLACED or ACCEPTED orders can be cancelled).'},
                    }
                args['order_id'] = cancellable[0]['order_id']
            return (
                await tool_caller('cancel_order', args)
                if tool_caller is not None
                else await call_mcp_tool(bearer_token, 'cancel_order', args)
            )

        if tool_caller is not None:
            return await tool_caller(approval.tool_name, approval.arguments)
        return await call_mcp_tool(bearer_token, approval.tool_name, approval.arguments)

    try:
        result = asyncio.run(_exec())
    except AgentError as exc:
        result = {'ok': False, 'error': exc.to_dict()}
    except Exception as exc:
        result = {'ok': False, 'error': {'code': 'MCP_CALL_FAILED', 'message': f'Could not execute action: {type(exc).__name__}'}}

    # Handle high-value (> INR 2000) two-stage challenge cleanly
    if isinstance(result, dict) and '_high_value_challenge' in result:
        pdata = result['_high_value_challenge']
        approval.status = PendingApproval.STATUS_APPROVED
        approval.resolved_at = timezone.now()
        approval.save(update_fields=['status', 'resolved_at'])
        hv_approval = PendingApproval.objects.create(
            user=user,
            conversation=approval.conversation,
            tool_name='confirm_high_value',
            arguments={'high_value_confirmation_id': pdata.get('high_value_confirmation_id')},
            summary=sanitize_text(pdata.get('summary') or 'High-value order requires explicit confirmation.'),
            status=PendingApproval.STATUS_PENDING,
        )
        return {
            'conversation_id': str(approval.conversation_id),
            'status': 'awaiting_approval',
            'response': hv_approval.summary,
            'pending_approval': {
                'approval_id': str(hv_approval.id),
                'tool_name': hv_approval.tool_name,
                'arguments': redact_args(hv_approval.arguments),
                'summary': hv_approval.summary,
            },
            'tool_trace': [{'tool': 'preview_order', 'status': 'success', 'input_summary': {}, 'output_summary': 'high_value_challenge'}],
        }

    approval.status = PendingApproval.STATUS_APPROVED
    approval.resolved_at = timezone.now()
    approval.save(update_fields=['status', 'resolved_at'])

    ok = bool(result.get('ok', False)) if isinstance(result, dict) else False
    rdata = result.get('data') or {} if isinstance(result, dict) else {}

    # Update conversation context cleanly after successful execution
    ctx = dict(conv.last_context or {})
    ctx['pending_question'] = None
    ctx['expected_answer'] = None
    pending_dish = ctx.pop('pending_dish', None)
    if ok:
        ctx = _extract_context_updates(approval.tool_name, result, ctx)
    conv.last_context = ctx
    conv.save(update_fields=['last_context', 'updated_at'])

    # Stage 2 of high-value orders: after confirming high-value challenge, require final place_order approval
    if ok and approval.tool_name == 'confirm_high_value' and rdata.get('confirmation_id'):
        final_approval = PendingApproval.objects.create(
            user=user,
            conversation=conv,
            tool_name='place_order',
            arguments={'confirmation_id': rdata['confirmation_id']},
            summary=sanitize_text(rdata.get('summary') or 'High-value amount acknowledged. Confirm to place your order.'),
            status=PendingApproval.STATUS_PENDING,
        )
        return {
            'conversation_id': str(approval.conversation_id),
            'status': 'awaiting_approval',
            'response': final_approval.summary,
            'pending_approval': {
                'approval_id': str(final_approval.id),
                'tool_name': final_approval.tool_name,
                'arguments': redact_args(final_approval.arguments),
                'summary': final_approval.summary,
            },
            'tool_trace': [{
                'tool': 'confirm_high_value',
                'status': 'success',
                'input_summary': redact_args(approval.arguments),
                'output_summary': 'ok',
            }],
        }

    if ok and approval.tool_name == 'place_order':
        response_msg = f'Order {rdata.get("order_reference", "")} placed! Status: {rdata.get("status", "PLACED")}, Total: {_fmt_inr(rdata.get("total", 0))}.'
    elif ok and approval.tool_name in ('add_to_cart', 'add_to_cart_batch'):
        total_text = _fmt_inr(rdata.get('total', 0))
        response_msg = f'Added successfully. Your cart total is {total_text}.'
    elif ok and approval.tool_name in ('remove_from_cart', 'update_cart_item', 'swap_cart_item'):
        items = rdata.get('items') or []
        total_text = _fmt_inr(rdata.get('total', 0))
        response_msg = f'Cart updated ({len(items)} item(s)). Cart total: {total_text}.' if items else 'Cart is now empty.'
    elif ok and approval.tool_name == 'clear_cart':
        response_msg = 'Your cart has been cleared.'
    elif ok and approval.tool_name == 'set_order_budget':
        eff = rdata.get('effective_budget')
        response_msg = f'Order budget updated. Effective budget is {_fmt_inr(eff)}.' if eff is not None else 'Order budget updated.'
    elif ok and approval.tool_name == 'cancel_order':
        ref = rdata.get('order_reference') or ''
        response_msg = f'Order {ref} cancelled. Status: {rdata.get("status", "CANCELLED")}.' if ref else f'Order cancelled. Status: {rdata.get("status", "CANCELLED")}.'
    elif ok:
        response_msg = f'Completed {approval.tool_name}.'
    else:
        response_msg = sanitize_text((result.get('error') or {}).get('message') or f'Failed to execute {approval.tool_name}.')

    trace = [{
        'tool': approval.tool_name,
        'status': 'success' if ok else 'error',
        'input_summary': redact_args(approval.arguments),
        'output_summary': 'ok' if ok else str((result.get('error') or {}).get('code', 'error')),
    }] + extra_trace

    return {
        'conversation_id': str(approval.conversation_id),
        'status': 'completed' if ok else 'error',
        'response': response_msg,
        'result': result,
        'tool_trace': trace,
    }


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Serialize a Server-Sent Event frame safely."""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f'event: {event}\ndata: {payload}\n\n'


def _chunk_response_text(text: str, words_per_chunk: int = 3) -> list[str]:
    """Split verified assistant text into progressive display chunks preserving whitespace/newlines."""
    if not text:
        return []
    tokens = re.findall(r'\S+\s*|\s+', text)
    chunks: list[str] = []
    for i in range(0, len(tokens), words_per_chunk):
        chunks.append(''.join(tokens[i:i + words_per_chunk]))
    return chunks


def stream_chat_message(
    user,
    message: str,
    conversation_id: str | None = None,
    *,
    tool_caller=None,
    intent_planner=None,
    discovered_tools: list[str] | None = None,
) -> Iterator[str]:
    """
    Yield finite SSE frames for an authenticated Genie chat turn:
      status -> meta -> tool* -> token* -> done (or error).
    Reuses process_chat_message() so MCP auth, safety guardrails, and persistence are never bypassed,
    and never exposes raw chain-of-thought or bearer tokens.
    """
    yield format_sse_event('status', {'stage': 'planning', 'message': 'Understanding your request...'})
    try:
        result = process_chat_message(
            user,
            message,
            conversation_id=conversation_id,
            tool_caller=tool_caller,
            intent_planner=intent_planner,
            discovered_tools=discovered_tools,
        )
    except AgentError as exc:
        yield format_sse_event('error', exc.to_dict())
        return
    except Exception:
        yield format_sse_event(
            'error',
            {'code': 'INTERNAL_ERROR', 'message': 'Something went wrong while processing your request.'},
        )
        return

    yield format_sse_event('meta', {'conversation_id': result['conversation_id']})

    for entry in result.get('tool_trace') or []:
        yield format_sse_event('tool', entry)

    response_text = sanitize_text(result.get('response') or '')
    for chunk in _chunk_response_text(response_text):
        yield format_sse_event('token', {'delta': chunk})

    yield format_sse_event('done', result)
