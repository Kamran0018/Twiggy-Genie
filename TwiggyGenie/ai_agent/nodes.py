"""LangGraph workflow nodes (no raw JWT tokens stored in state)."""

import html
import logging
import re
import time
from decimal import Decimal
from typing import Any

from .errors import AgentError
from .state import AgentState
from .tool_adapter import (
    normalize_tool_arguments,
    redact_args,
    requires_approval,
    validate_tool_name,
)

logger = logging.getLogger(__name__)

_HTML_ENTITY_NBSP = re.compile(r'(&#xA0;|&#xa0;|&#160;|&nbsp;|\u00a0)')

_RECOMMEND_PATTERN = re.compile(
    r'(kuch\s+accha|kya\s+kha|khana\s+batao|suggest|recommend|best\s+food|what\s+should\s+i\s+eat|'
    r'food\s+under|any\s+food|something\s+special|special\s+for\s+me|kuch\s+special)',
    re.IGNORECASE,
)
_SPECIAL_RECOMMEND_PATTERN = re.compile(
    r'(order\s+somethings?(?:\s+\w+)?\s+for\s+me|order\s+somethings?\s+special|somethings?\s+special\s+for\s+me|kuch\s+special|kuch\s+bhi\s+order|surprise\s+me|chef.?s?\s+choice)',
    re.IGNORECASE,
)
_ADD_ANY_FOOD_PATTERN = re.compile(
    r'\badd\s+any\s+(?:food|dish|meal|item)\b',
    re.IGNORECASE,
)
_ADD_ANY_PATTERN = re.compile(
    r'\b(add\s+any|add\s+anything|koi\s+bhi\s+add|add\s+one)\b',
    re.IGNORECASE,
)
_ANYTHING_CHOICE_PATTERN = re.compile(
    r'^(anything|any|any\s+one|kuch\s*bhi|koi\s*bhi|you\s+choose|pick\s+one|surprise\s+me)[.!?\s]*$',
    re.IGNORECASE,
)
_REMOVE_IT_PATTERN = re.compile(
    r'\b(remove\s+it|remove\s+this\s+item|delete\s+it|hata\s*do)\b',
    re.IGNORECASE,
)
_ADD_ONE_MORE_PATTERN = re.compile(
    r'\b(add\s+one\s+more|ek\s+aur|make\s+it\s+two)\b',
    re.IGNORECASE,
)
_BUDGET_PATTERN = re.compile(
    r'(?:budget|under|below|within|₹|rs\.?|inr)\s*(\d+(?:\.\d{1,2})?)|(\d+(?:\.\d{1,2})?)\s*(?:mein|me|ke\s+andar|rupees|rs\.?|₹)',
    re.IGNORECASE,
)
_STANDALONE_NUMBER_PATTERN = re.compile(r'^\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)\s*(?:rupees|rs\.?|₹|inr)?\s*$', re.IGNORECASE)

_DIET_NONVEG_RE = re.compile(r'\b(non[\s-]?veg(?:etarian)?)\b', re.IGNORECASE)
_DIET_JAIN_RE = re.compile(r'\bjain\b', re.IGNORECASE)
_DIET_EGG_RE = re.compile(r'\b(eggetarian|egg)\b', re.IGNORECASE)
_DIET_VEG_RE = re.compile(r'\b(veg|vegetarian)\b', re.IGNORECASE)

_ASK_DIET_RE = re.compile(
    r'(veg\s+(?:or|ya)\s+non[\s-]?veg|non[\s-]?veg\s+(?:or|ya)\s+veg|which\s+diet|diet\s+preference)',
    re.IGNORECASE,
)
_CHANGE_FOOD_RE = re.compile(
    r'\b(?:change|switch)(?:\s+[a-z\s]+)?\s+to\s+([a-z][a-z\s]{1,24}?)(?:\s+(?:under|below|within|for|instead|please|in)\b|[.!?,]|$)',
    re.IGNORECASE,
)
_FOOD_REQUEST_RE = re.compile(
    r'\b(?:order|want|craving|need|get\s+me|give\s+me|search(?:\s+for)?|looking\s+for|find|show(?:\s+me)?)\s+'
    r'(?:(?:a|an|some|the|any|veg|vegetarian|non[\s-]?veg(?:etarian)?|jain|eggetarian|spicy|mild)\s+)*'
    r'([a-z][a-z\s]{1,24}?)(?:\s+(?:for\s+me|under|below|within|instead|please|in|from|near|options?|dikhao|chahiye|batao)\b|[.!?,]|$)',
    re.IGNORECASE,
)
_FOOD_INSTEAD_RE = re.compile(
    r'\b([a-z]{3,20})\s+instead\b',
    re.IGNORECASE,
)
_ORDER_VERB_RE = re.compile(
    r'\b(order|want|craving|need|get\s+me|give\s+me|mangwana|chahiye|khana\s+hai)\b',
    re.IGNORECASE,
)
_CUISINE_MAP = {
    'south indian': 'South Indian',
    'north indian': 'North Indian',
    'chinese': 'Chinese',
    'biryani': 'Biryani',
    'street food': 'Street Food',
    'desserts': 'Desserts',
    'dessert': 'Desserts',
    'healthy': 'Healthy',
    'seafood': 'Seafood',
}


def _match_cuisine(text: str | None) -> str | None:
    if not text:
        return None
    norm = re.sub(r'[^a-z\s]', '', text.lower()).strip()
    if norm in _CUISINE_MAP:
        return _CUISINE_MAP[norm]
    return None
_FOOD_STOP_WORDS = {
    'me', 'something', 'somethings', 'anything', 'anythings', 'any', 'food', 'foods',
    'dish', 'dishes', 'meal', 'meals', 'item', 'items', 'stuff', 'special', 'specials',
    'restaurant', 'restaurants', 'places', 'place', 'options', 'menu', 'cart',
    'order', 'orders', 'my', 'last', 'veg', 'vegetarian', 'nonveg', 'non', 'jain', 'egg',
    'eggetarian', 'good', 'best', 'nice', 'budget', 'cheap', 'tasty', 'accha', 'kuch', 'koi',
    'it', 'this', 'that', 'one', 'two', 'both', 'more', 'please', 'for', 'the', 'a', 'an',
    'dikhao', 'batao', 'near', 'here', 'from', 'with', 'without', 'all', 'under', 'below',
    'within', 'cancel', 'track', 'place', 'clear', 'show', 'view', 'history', 'dinner',
    'lunch', 'breakfast', 'snack', 'snacks', 'else', 'different', 'another', 'other',
    'surprise', 'random', 'anything', 'somethin',
}


def _extract_requested_diet(message: str) -> str | None:
    text = (message or '').strip()
    if not text:
        return None
    if _DIET_NONVEG_RE.search(text):
        return 'nonveg'
    if _DIET_JAIN_RE.search(text):
        return 'jain'
    if _DIET_EGG_RE.search(text):
        return 'eggetarian'
    if _DIET_VEG_RE.search(text):
        return 'veg'
    return None


def _clean_food_candidate(raw: str | None) -> str | None:
    if not raw:
        return None
    norm_tokens: list[str] = []
    for raw_tok in re.findall(r'[a-z]+', raw.lower()):
        if len(raw_tok) < 3 or raw_tok in _FOOD_STOP_WORDS:
            continue
        # Strip trailing plural 's' BEFORE re-checking stop words so "somethings" -> "something" is ignored.
        tok = (
            raw_tok[:-1]
            if len(raw_tok) > 4
            and raw_tok.endswith('s')
            and raw_tok not in ('doss', 'lassi', 'momos', 'noodles', 'tacos', 'chips', 'fries', 'desserts')
            else raw_tok
        )
        if tok in _FOOD_STOP_WORDS:
            continue
        norm_tokens.append(tok)
    if not norm_tokens:
        return None
    return ' '.join(norm_tokens[:2])


def _extract_requested_food(message: str) -> str | None:
    text = (message or '').strip()
    if not text:
        return None
    # Skip order/cart management phrases and pure dietary restaurant discovery.
    if re.search(r'\b(cancel|track|place\s+order|show\s+(?:my\s+)?cart|view\s+cart|clear\s+cart|my\s+orders|restaurants?\s+(?:dikhao|near|in))\b', text, re.IGNORECASE):
        return None
    m_change = _CHANGE_FOOD_RE.search(text)
    if m_change:
        return _clean_food_candidate(m_change.group(1))
    m_instead = _FOOD_INSTEAD_RE.search(text)
    if m_instead:
        return _clean_food_candidate(m_instead.group(1))
    m_req = _FOOD_REQUEST_RE.search(text)
    if m_req:
        return _clean_food_candidate(m_req.group(1))
    return None


def _clear_stale_recommendations(ctx: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(ctx or {})
    cleaned.pop('recommendations', None)
    cleaned.pop('last_dishes', None)
    cleaned.pop('last_restaurants', None)
    cleaned.pop('pending_dish', None)
    return cleaned


def _format_no_match_message(
    food: str | None,
    diet: str | None,
    budget: Decimal | None,
    search_meta: dict[str, Any] | None = None,
) -> str:
    diet_label = {'veg': 'veg ', 'nonveg': 'non-veg ', 'jain': 'jain ', 'eggetarian': 'eggetarian '}.get(
        (diet or '').lower(), ''
    )
    food_label = food or 'dish'
    budget_part = f' within {_fmt_inr(budget)}' if budget is not None else ''
    meta = search_meta or {}
    city = meta.get('city') or ''
    city_part = f' in {city}' if city else ''
    cuisines = meta.get('available_cuisines_in_city') or []
    other_cities = meta.get('available_in_cities') or []
    cats_text = f' Available categories{city_part}: {", ".join(cuisines)}.' if cuisines else ''

    if meta:
        if meta.get('exists_at_higher_budget'):
            return (
                f'No matching {diet_label}{food_label} was found{budget_part}{city_part}. '
                f'Matching options exist at higher prices — would you like to increase your budget?{cats_text}'
            )
        if other_cities:
            return (
                f'No matching {diet_label}{food_label} was found{budget_part}{city_part} — '
                f'it is not currently available in {city or "your city"} (increasing the budget won\'t help). '
                f'It is available in {", ".join(other_cities)}.{cats_text}'
            )
        return (
            f'No matching {diet_label}{food_label} was found{budget_part}{city_part} — '
            f'it is not currently available on the menu right now (increasing the budget won\'t help).{cats_text}'
        )

    return (
        f'No matching {diet_label}{food_label} was found{budget_part}. '
        'Would you like to try another food category or increase your budget?'
    )


def _filter_restaurants_strict(
    restaurants: list[dict[str, Any]],
    *,
    query: str | None = None,
    strict_diet: str | None = None,
) -> list[dict[str, Any]]:
    """Enforce exact query substring and explicit nonveg match on returned dishes (safety belt)."""
    q_norm = query.strip().lower() if query else None
    if not q_norm and strict_diet != 'nonveg':
        return restaurants
    filtered: list[dict[str, Any]] = []
    for rest in restaurants:
        if 'matched_dishes' not in rest:
            if strict_diet != 'nonveg':
                filtered.append(rest)
            continue
        dishes = []
        for d in rest.get('matched_dishes') or []:
            d_name = (d.get('name') or '').lower()
            if q_norm and q_norm not in d_name:
                continue
            if strict_diet == 'nonveg' and (d.get('veg_type') or '').lower() != 'nonveg':
                continue
            dishes.append(d)
        if dishes:
            r_copy = dict(rest)
            r_copy['matched_dishes'] = dishes
            filtered.append(r_copy)
    return filtered


def sanitize_text(text: str | None) -> str:
    """Normalize non-breaking spaces and stray HTML NBSP entities to plain spaces."""
    if not text:
        return ''
    cleaned = _HTML_ENTITY_NBSP.sub(' ', str(text))
    # Decode any stray numeric/named whitespace entities without altering markup safety.
    if '&#' in cleaned:
        cleaned = html.unescape(cleaned).replace('\u00a0', ' ')
    return cleaned


def _is_add_any_food_request(message: str) -> bool:
    return bool(_ADD_ANY_FOOD_PATTERN.search(message or ''))


def _is_recommendation_request(message: str, planned: dict[str, Any], last_context: dict[str, Any] | None = None) -> bool:
    if (planned.get('intent') or '').strip().lower() in ('recommend', 'special_recommend', 'order_food'):
        return True
    if _RECOMMEND_PATTERN.search(message or ''):
        return True
    ctx = last_context or {}
    if ctx.get('pending_question') in ('ask_budget', 'ask_diet') and (
        _extract_budget_from_message(message, allow_standalone=True) is not None
        or _extract_requested_diet(message) is not None
    ):
        return True
    return False


def _extract_budget_from_message(message: str, *, allow_standalone: bool = False) -> Decimal | None:
    text = (message or '').strip()
    match = _BUDGET_PATTERN.search(text)
    if match:
        raw = match.group(1) or match.group(2)
    elif allow_standalone:
        sm = _STANDALONE_NUMBER_PATTERN.match(text)
        raw = sm.group(1) if sm else None
    else:
        return None
    if not raw:
        return None
    try:
        value = Decimal(raw)
        return value if value > 0 else None
    except Exception:
        return None


_WORD_QTY = {
    'one': 1, 'ek': 1, 'a': 1, 'an': 1,
    'two': 2, 'do': 2, 'couple': 2,
    'three': 3, 'teen': 3,
    'four': 4, 'char': 4,
    'five': 5, 'paanch': 5,
}
_REMOVE_LAST_RE = re.compile(r'\b(remove|delete)\s+(?:the\s+)?last\s+(?:item|dish)\b', re.IGNORECASE)
_REMAINING_BUDGET_RE = re.compile(
    r'\b(remaining\s+budget|budget\s+(?:left|remaining|kitna\s+bacha)|how\s+much\s+budget\s+is\s+left|my\s+budget)\b',
    re.IGNORECASE,
)
_CAP_CART_RE = re.compile(
    r'\b(?:make|keep|bring)\s+(?:my\s+)?cart\s+(?:under|below|within)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)',
    re.IGNORECASE,
)
_SHOW_ANOTHER_RE = re.compile(
    r'^(?:show\s+another|another\s+one|next\s+(?:one|option)|something\s+else|show\s+more|aur\s+dikhao|dusra\s+dikhao)[.!?\s]*$',
    re.IGNORECASE,
)
_THIS_ONE_RE = re.compile(
    r'\b(?:add\s+this(?:\s+one)?|add\s+that(?:\s+one)?|this\s+one|that\s+one|ye\s+(?:wala|add\s+kar\s*do)|woh\s+wala)\b',
    re.IGNORECASE,
)


def _extract_quantity(message: str) -> int:
    text = (message or '').strip().lower()
    m_num = re.search(r'\b(\d{1,2})\s+(?:x\s*)?[a-z]', text)
    if m_num:
        qty = int(m_num.group(1))
        if 1 <= qty <= 50:
            return qty
    m_word = re.search(r'\b(?:add|order|want|get)\s+(one|two|three|four|five|ek|do|teen|char|paanch)\b', text)
    if m_word:
        return _WORD_QTY[m_word.group(1)]
    return 1


def _dish_reason(d: dict[str, Any], budget: Decimal | None) -> str:
    tags: list[str] = []
    if d.get('rating') and float(d['rating']) >= 4.5:
        tags.append(f'Top rated ({float(d["rating"]):.1f}★)')
    if d.get('eta_minutes') is not None and int(d['eta_minutes']) <= 25:
        tags.append(f'Fast (~{d["eta_minutes"]} min)')
    if d.get('jain_friendly'):
        tags.append('Jain-friendly')
    if budget is not None:
        tags.append(f'Fits {_fmt_inr(budget)}')
    return ' · '.join(tags[:2]) if tags else 'Matches your preferences'


def _fmt_inr(value: Decimal | float | int) -> str:
    dec = Decimal(str(value))
    return f'₹{int(dec)}' if dec == int(dec) else f'₹{dec:.2f}'


def _pick_single_special_dish(
    restaurants: list[dict[str, Any]],
    budget: Decimal | None,
) -> dict[str, Any] | None:
    """
    Pick the single best real eligible dish within budget for 'Order something special for me'.
    Prefers dishes labeled 'special' when available, then highest rating, lowest ETA, lowest price.
    Never invents dishes or exceeds budget.
    """
    candidates: list[dict[str, Any]] = []
    for rest in restaurants:
        r_name = sanitize_text(rest.get('name') or 'Unknown Restaurant')
        r_id = rest.get('id') or ''
        for dish in rest.get('matched_dishes') or []:
            if not dish.get('id') or not dish.get('name') or dish.get('price') is None:
                continue
            price = Decimal(str(dish['price']))
            if budget is not None and price > budget:
                continue
            name = sanitize_text(dish['name'])
            candidates.append({
                'dish_id': dish['id'],
                'dish_name': name,
                'restaurant_id': r_id,
                'restaurant_name': r_name,
                'veg_type': dish.get('veg_type') or '',
                'jain_friendly': bool(dish.get('jain_friendly', False)),
                'allergens': list(dish.get('allergens') or []),
                'price': float(price),
                'rating': float(dish.get('rating') or 0),
                'eta_minutes': dish.get('eta_minutes'),
                'is_special': 1 if 'special' in name.lower() else 0,
                'quantity': 1,
            })
    if not candidates:
        return None
    candidates.sort(
        key=lambda d: (
            -d['is_special'],
            -d['rating'],
            d['eta_minutes'] if d['eta_minutes'] is not None else 999,
            Decimal(str(d['price'])),
        )
    )
    return candidates[0]


def _build_dish_recommendations(
    restaurants: list[dict[str, Any]],
    budget: Decimal | None,
) -> tuple[list[str], list[dict[str, Any]], str]:
    """
    Build 3-5 numbered dish or same-restaurant combo recommendations from actual MCP results.
    Ranked by rating desc, ETA asc, and price asc.
    Returns (formatted_lines, structured_recommendations_for_context, top_reason).
    """
    candidates: list[dict[str, Any]] = []
    by_restaurant: dict[str, list[dict[str, Any]]] = {}

    for rest in restaurants:
        r_name = sanitize_text(rest.get('name') or 'Unknown Restaurant')
        r_id = rest.get('id') or r_name
        r_cuisine = sanitize_text(rest.get('cuisine') or '')
        for dish in rest.get('matched_dishes') or []:
            if dish.get('price') is None or not dish.get('name'):
                continue
            price = Decimal(str(dish['price']))
            if budget is not None and price > budget:
                continue
            entry = {
                'dish_id': dish.get('id'),
                'dish_name': sanitize_text(dish['name']),
                'restaurant_id': r_id,
                'restaurant_name': r_name,
                'cuisine': r_cuisine,
                'veg_type': dish.get('veg_type') or '',
                'jain_friendly': bool(dish.get('jain_friendly', False)),
                'allergens': list(dish.get('allergens') or []),
                'price': price,
                'rating': float(dish.get('rating') or 0),
                'eta_minutes': dish.get('eta_minutes'),
            }
            candidates.append(entry)
            by_restaurant.setdefault(r_id, []).append(entry)

    if not candidates:
        return [], [], ''

    # Rank by rating desc, ETA asc, price asc
    candidates.sort(key=lambda d: (-d['rating'], d['eta_minutes'] if d['eta_minutes'] is not None else 999, d['price']))

    lines: list[str] = []
    rec_items: list[dict[str, Any]] = []
    used_dishes: set[tuple[str, str]] = set()
    used_restaurants: set[str] = set()

    def _add_single(d: dict[str, Any]) -> None:
        idx = len(lines) + 1
        reason = _dish_reason(d, budget)
        rating_part = f' | ★{d["rating"]:.1f}' if d.get('rating') else ''
        eta_part = f' | ~{d["eta_minutes"]} min' if d.get('eta_minutes') is not None else ''
        lines.append(
            f'{idx}. {d["dish_name"]} ({d["restaurant_name"]}) — '
            f'{_fmt_inr(d["price"])} | Total: {_fmt_inr(d["price"])}{rating_part}{eta_part} [{reason}]'
        )
        rec_items.append({
            'index': idx,
            'type': 'single',
            'dish_id': d['dish_id'],
            'dish_name': d['dish_name'],
            'restaurant_id': d['restaurant_id'],
            'restaurant_name': d['restaurant_name'],
            'cuisine': d.get('cuisine', ''),
            'veg_type': d['veg_type'],
            'jain_friendly': d['jain_friendly'],
            'allergens': d['allergens'],
            'reason': reason,
            'price': float(d['price']),
            'rating': d['rating'],
            'eta_minutes': d['eta_minutes'],
            'items': [{
                'dish_id': d['dish_id'],
                'dish_name': d['dish_name'],
                'restaurant_id': d['restaurant_id'],
                'restaurant_name': d['restaurant_name'],
                'cuisine': d.get('cuisine', ''),
                'veg_type': d['veg_type'],
                'jain_friendly': d['jain_friendly'],
                'allergens': d['allergens'],
                'reason': reason,
                'price': float(d['price']),
                'rating': d['rating'],
                'eta_minutes': d['eta_minutes'],
                'quantity': 1,
            }],
        })

    for d in candidates:
        if len(lines) >= 3:
            break
        key = (d['restaurant_id'], str(d['dish_id'] or d['dish_name']))
        if d['restaurant_id'] in used_restaurants and len(by_restaurant) > 1:
            continue
        used_dishes.add(key)
        used_restaurants.add(d['restaurant_id'])
        _add_single(d)

    if budget is not None and len(lines) < 5:
        combos: list[tuple[float, Decimal, dict[str, Any], dict[str, Any]]] = []
        for r_dishes in by_restaurant.values():
            if len(r_dishes) < 2:
                continue
            top_r = sorted(r_dishes, key=lambda d: (-d['rating'], d['price']))[:6]
            for i in range(len(top_r)):
                for j in range(i + 1, len(top_r)):
                    a, b = top_r[i], top_r[j]
                    total = a['price'] + b['price']
                    if total <= budget:
                        combos.append((a['rating'] + b['rating'], total, a, b))
        combos.sort(key=lambda c: (-c[0], -c[1]))
        seen_combo_rests: set[str] = set()
        for _, total, a, b in combos:
            if len(lines) >= 5:
                break
            if a['restaurant_id'] in seen_combo_rests:
                continue
            seen_combo_rests.add(a['restaurant_id'])
            idx = len(lines) + 1
            lines.append(
                f'{idx}. Combo: {a["dish_name"]} ({_fmt_inr(a["price"])}) + '
                f'{b["dish_name"]} ({_fmt_inr(b["price"])}) '
                f'from {a["restaurant_name"]} — Total: {_fmt_inr(total)}'
            )
            rec_items.append({
                'index': idx,
                'type': 'combo',
                'dish_id': a['dish_id'],
                'dish_name': f'{a["dish_name"]} + {b["dish_name"]}',
                'restaurant_id': a['restaurant_id'],
                'restaurant_name': a['restaurant_name'],
                'veg_type': a['veg_type'],
                'price': float(total),
                'rating': round((a['rating'] + b['rating']) / 2.0, 2),
                'eta_minutes': max(a['eta_minutes'] or 0, b['eta_minutes'] or 0) or None,
                'items': [
                    {
                        'dish_id': a['dish_id'], 'dish_name': a['dish_name'],
                        'restaurant_id': a['restaurant_id'], 'restaurant_name': a['restaurant_name'],
                        'veg_type': a['veg_type'], 'price': float(a['price']),
                        'rating': a['rating'], 'eta_minutes': a['eta_minutes'], 'quantity': 1,
                    },
                    {
                        'dish_id': b['dish_id'], 'dish_name': b['dish_name'],
                        'restaurant_id': b['restaurant_id'], 'restaurant_name': b['restaurant_name'],
                        'veg_type': b['veg_type'], 'price': float(b['price']),
                        'rating': b['rating'], 'eta_minutes': b['eta_minutes'], 'quantity': 1,
                    },
                ],
            })

    if len(lines) < 3:
        for d in candidates:
            if len(lines) >= 5:
                break
            key = (d['restaurant_id'], str(d['dish_id'] or d['dish_name']))
            if key in used_dishes:
                continue
            used_dishes.add(key)
            _add_single(d)

    top = candidates[0]
    reasons: list[str] = []
    if top.get('rating'):
        reasons.append(f'rated {top["rating"]:.1f}★')
    if top.get('eta_minutes') is not None:
        reasons.append(f'~{top["eta_minutes"]} min ETA')
    if budget is not None:
        reasons.append(f'fits within {_fmt_inr(budget)}')
    top_reason = (
        f'Why #1: {top["dish_name"]} from {top["restaurant_name"]} is top-ranked ('
        + (', '.join(reasons) if reasons else 'best available match')
        + ').'
    )
    return lines[:5], rec_items[:5], top_reason


def _recommendation_cards(rec_items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Build synchronized dish cards from structured recommendations."""
    dishes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in rec_items:
        for it in rec.get('items') or []:
            did = it.get('dish_id')
            if not did or did in seen:
                continue
            seen.add(did)
            dishes.append({
                'id': did,
                'name': it.get('dish_name') or '',
                'restaurant_id': it.get('restaurant_id') or '',
                'restaurant_name': it.get('restaurant_name') or '',
                'cuisine': it.get('cuisine') or rec.get('cuisine') or '',
                'price': it.get('price'),
                'veg_type': it.get('veg_type') or '',
                'jain_friendly': bool(it.get('jain_friendly', rec.get('jain_friendly', False))),
                'allergens': list(it.get('allergens', rec.get('allergens', [])) or []),
                'reason': it.get('reason') or rec.get('reason') or '',
                'rating': it.get('rating'),
                'eta_minutes': it.get('eta_minutes'),
            })
    return {'mode': 'recommendations', 'dishes': dishes[:6]} if dishes else None


def _pick_best_existing_dish(last_context: dict[str, Any], budget: Decimal | None) -> dict[str, Any] | None:
    """Pick the best already-fetched dish from last_context without re-searching."""
    recs = last_context.get('recommendations') or []
    for rec in recs:
        if rec.get('type') == 'single' and rec.get('items'):
            it = rec['items'][0]
            price = it.get('price')
            if budget is None or price is None or Decimal(str(price)) <= budget:
                return it
    for rec in recs:
        if rec.get('items'):
            it = rec['items'][0]
            price = it.get('price')
            if budget is None or price is None or Decimal(str(price)) <= budget:
                return it

    last_dishes = last_context.get('last_dishes') or []
    eligible = []
    for d in last_dishes:
        if not d.get('id'):
            continue
        price = d.get('price')
        if budget is not None and price is not None and Decimal(str(price)) > budget:
            continue
        eligible.append({
            'dish_id': d['id'],
            'dish_name': d.get('name') or 'Dish',
            'restaurant_id': d.get('restaurant_id') or last_context.get('last_restaurant_id') or '',
            'restaurant_name': d.get('restaurant_name') or 'the restaurant',
            'veg_type': d.get('veg_type') or '',
            'price': price,
            'rating': d.get('rating') or 0,
            'eta_minutes': d.get('eta_minutes'),
            'quantity': 1,
        })
    if not eligible:
        return None
    eligible.sort(key=lambda x: (-float(x.get('rating') or 0), x.get('eta_minutes') if x.get('eta_minutes') is not None else 999, float(x.get('price') or 0)))
    return eligible[0]


def _resolve_restaurant_id(raw_id: str | None, last_context: dict[str, Any]) -> str | None:
    """Resolve display names or numeric suffixes (e.g. '109' or 'Urban Junction 109') to real IDs."""
    if not raw_id:
        return raw_id
    val = str(raw_id).strip()
    rests = last_context.get('last_restaurants') or []
    for r in rests:
        if r.get('id') == val:
            return val
    val_low = val.lower()
    for r in rests:
        r_name = (r.get('name') or '').strip()
        if r_name.lower() == val_low or (val.isdigit() and r_name.lower().endswith(f' {val_low}')):
            return r['id']
    return val


def _resolve_selection_from_context(message: str, last_context: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve numbered selections ('1, 2', 'first one', 'both') or dish names from last_context."""
    recs = last_context.get('recommendations') or []
    last_dishes = last_context.get('last_dishes') or []
    msg_low = (message or '').strip().lower()

    if re.search(r'\b(cancel|track|view\s+cart|show\s+cart|show\s+my\s+cart|place\s+order|clear\s+cart|my\s+orders|list\s+orders)\b', msg_low):
        return []

    selected: list[dict[str, Any]] = []
    seen_dish_ids: set[str] = set()

    def _add_item(it: dict[str, Any]):
        did = it.get('dish_id')
        if did and did not in seen_dish_ids:
            seen_dish_ids.add(did)
            selected.append(it)

    is_add_or_select = bool(re.search(r'\b(add|select|order|kar\s*do|le\s*lo|both|first|second|third)\b', msg_low)) or bool(
        re.fullmatch(r'[\d\s,and]+', msg_low)
    )
    if recs and is_add_or_select:
        indices: list[int] = []
        for m in re.findall(r'\b([1-5])\b', msg_low):
            indices.append(int(m))
        if 'first' in msg_low:
            indices.append(1)
        if 'second' in msg_low:
            indices.append(2)
        if 'third' in msg_low:
            indices.append(3)
        if 'both' in msg_low and len(recs) >= 2:
            indices.extend([1, 2])
        for idx in indices:
            for r in recs:
                if r.get('index') == idx:
                    for it in r.get('items') or []:
                        _add_item(it)

    # Resolve "that one" / "add this" / "this one" against pending_dish or recommendation #1
    if _THIS_ONE_RE.search(msg_low):
        qty = _extract_quantity(msg_low)
        pending_d = last_context.get('pending_dish')
        if pending_d and pending_d.get('dish_id'):
            it = dict(pending_d)
            it['quantity'] = qty
            _add_item(it)
            return selected
        if recs and recs[0].get('items'):
            it = dict(recs[0]['items'][0])
            it['quantity'] = qty
            _add_item(it)
            return selected

    # Match dish names when ordering/adding OR when the user types an exact dish name alone (e.g. "dabeli")
    has_add_verb = bool(re.search(r'\b(add|kar\s*do|le\s*lo|chahiye|order)\b', msg_low))
    if has_add_verb or (msg_low and len(msg_low.split()) <= 4):
        explicit_qty = _extract_quantity(msg_low) if has_add_verb else 1
        for r in recs:
            for it in r.get('items') or []:
                d_name = (it.get('dish_name') or '').lower()
                if d_name and (d_name in msg_low if has_add_verb else msg_low in d_name):
                    it_copy = dict(it)
                    it_copy['quantity'] = explicit_qty
                    _add_item(it_copy)
        for d in last_dishes:
            d_name = (d.get('name') or '').lower()
            if d_name and d.get('id') and (d_name in msg_low if has_add_verb else msg_low in d_name):
                _add_item({
                    'dish_id': d['id'],
                    'dish_name': d['name'],
                    'restaurant_id': d.get('restaurant_id') or last_context.get('last_restaurant_id'),
                    'restaurant_name': d.get('restaurant_name') or '',
                    'price': d.get('price'),
                    'quantity': explicit_qty,
                })

    return selected


def _merge_search_context(last_context: dict[str, Any], rests: list[dict[str, Any]]) -> dict[str, Any]:
    updated = dict(last_context or {})
    updated['last_restaurants'] = [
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
        updated['last_restaurant_id'] = rests[0]['id']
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
        updated['last_dishes'] = dishes_acc[:25]
    return updated


def make_nodes(tool_caller, intent_planner):
    """
    Factory binding runtime-only async `tool_caller` and `intent_planner` callables
    so bearer tokens remain strictly in closure/request scope, never in state.
    """

    async def receive_message(state: AgentState) -> dict[str, Any]:
        message = sanitize_text(state.get('message')).strip()
        if not message:
            return {
                'status': 'error',
                'error': {'code': 'INVALID_INPUT', 'message': 'Message cannot be empty.'},
                'response': 'Please enter a message.',
            }
        return {
            'message': message,
            'tool_trace': list(state.get('tool_trace') or []),
            'tool_calls_count': int(state.get('tool_calls_count') or 0),
            'max_tool_calls': int(state.get('max_tool_calls') or 6),
        }

    async def understand_intent(state: AgentState) -> dict[str, Any]:
        if state.get('status') == 'error':
            return {}
        msg_text = state['message']
        last_context = state.get('last_context') or {}
        profile_prefs = state.get('profile_preferences') or {}

        # Module 14 intelligent cart/reference fast-paths (strictly read-only MCP view_cart first; never mutates silently!)
        if _REMAINING_BUDGET_RE.search(msg_text):
            return {
                'current_intent': 'budget_status',
                'planned_action': {'intent': 'budget_status', 'tool_name': 'view_cart', 'arguments': {}},
            }
        if _REMOVE_LAST_RE.search(msg_text):
            return {
                'current_intent': 'remove_last_item',
                'planned_action': {'intent': 'remove_last_item', 'tool_name': 'view_cart', 'arguments': {}},
            }
        m_cap = _CAP_CART_RE.search(msg_text)
        if m_cap:
            target_cap = float(Decimal(m_cap.group(1)))
            return {
                'current_intent': 'cap_cart_budget',
                'planned_action': {
                    'intent': 'cap_cart_budget',
                    'tool_name': 'view_cart',
                    'arguments': {},
                    'target_budget': target_cap,
                },
            }
        if _SHOW_ANOTHER_RE.match(msg_text):
            return {
                'current_intent': 'show_another',
                'planned_action': {'intent': 'show_another', 'tool_name': None, 'arguments': {}},
            }

        # Fast-path 0: user answers a pending diet question (e.g. "veg" / "non-veg")
        # Resolve diet while keeping requested_food, requested_cuisine, active_budget, and city!
        msg_diet = _extract_requested_diet(msg_text)
        if (
            last_context.get('pending_question') == 'ask_diet'
            and msg_diet is not None
            and len(msg_text.split()) <= 5
        ):
            req_food = last_context.get('requested_food') or _extract_requested_food(msg_text)
            req_cuisine = last_context.get('requested_cuisine') or req_food
            budget_val = last_context.get('active_budget')
            if budget_val is None:
                eb = _extract_budget_from_message(msg_text)
                budget_val = float(eb) if eb is not None else None
            profile_diet = (profile_prefs.get('diet') or '').lower()
            if msg_diet == 'nonveg' and profile_diet in ('veg', 'jain', 'eggetarian'):
                food_label = req_food or 'dishes'
                cleared = _clear_stale_recommendations(last_context)
                cleared.update({
                    'pending_question': None,
                    'expected_answer': None,
                    'requested_food': req_food,
                    'requested_cuisine': req_cuisine,
                    'requested_diet': msg_diet,
                    'current_intent': 'ORDER_FOOD',
                })
                return {
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': req_food,
                    'requested_cuisine': req_cuisine,
                    'requested_diet': msg_diet,
                    'pending_question': None,
                    'expected_answer': None,
                    'last_context': cleared,
                    'status': 'completed',
                    'cards': None,
                    'response': (
                        f'Your profile diet is set to {profile_diet}, so I cannot show non-veg {food_label}. '
                        f'You can update your diet preference in My Profile or ask for veg {food_label}.'
                    ),
                }
            args: dict[str, Any] = {'diet': msg_diet}
            if req_food:
                args['query'] = req_food
            if budget_val is not None:
                args['max_price'] = float(budget_val)
                args['max_total'] = float(budget_val)
                args['order_budget'] = float(budget_val)
            if last_context.get('explicit_city'):
                args['city'] = last_context['explicit_city']
            cleared = _clear_stale_recommendations(last_context)
            cleared.update({
                'current_intent': 'ORDER_FOOD',
                'requested_food': req_food,
                'requested_cuisine': req_cuisine,
                'requested_diet': msg_diet,
                'pending_question': None,
                'expected_answer': None,
                'active_budget': float(budget_val) if budget_val is not None else None,
            })
            return {
                'current_intent': 'ORDER_FOOD',
                'requested_food': req_food,
                'requested_cuisine': req_cuisine,
                'requested_diet': msg_diet,
                'active_budget': float(budget_val) if budget_val is not None else None,
                'pending_question': None,
                'expected_answer': None,
                'last_context': cleared,
                'planned_action': {
                    'intent': 'ORDER_FOOD',
                    'tool_name': 'search_restaurants',
                    'arguments': args,
                },
            }

        # Fast-path 0.5: user replies with a bare category/cuisine or dish name (e.g. "biryani", "Chinese", "South Indian")
        # after a no-match category prompt (or names a known cuisine directly).
        bare_cuisine = _match_cuisine(msg_text) if len(msg_text.split()) <= 3 else None
        is_category_pending = last_context.get('pending_question') == 'choose_category'
        is_non_food_reply = bool(
            re.search(
                r'\b(yes|no|yeah|nope|ok|okay|haan|nahi|anything|any|cancel|track|cart|orders?|menu|place|clear|help|hi|hello)\b',
                msg_text,
                re.IGNORECASE,
            )
        )
        if (
            not is_non_food_reply
            and _extract_budget_from_message(msg_text, allow_standalone=True) is None
            and _extract_requested_diet(msg_text) is None
            and (
                bare_cuisine is not None
                or (is_category_pending and len(msg_text.split()) <= 3 and _clean_food_candidate(msg_text))
            )
        ):
            budget_val = last_context.get('active_budget')
            eff_diet = last_context.get('requested_diet') or profile_prefs.get('diet')
            args: dict[str, Any] = {}
            if bare_cuisine is not None:
                args['cuisine'] = bare_cuisine
                next_food = None
                next_cuisine = bare_cuisine
            else:
                picked = _clean_food_candidate(msg_text)
                args['query'] = picked
                next_food = picked
                next_cuisine = picked
            if eff_diet:
                args['diet'] = eff_diet
            if budget_val is not None:
                args['max_total'] = float(budget_val)
                args['order_budget'] = float(budget_val)
                if next_food:
                    args['max_price'] = float(budget_val)
            if last_context.get('explicit_city'):
                args['city'] = last_context['explicit_city']
            cleared = _clear_stale_recommendations(last_context)
            cleared.update({
                'current_intent': 'ORDER_FOOD',
                'requested_food': next_food,
                'requested_cuisine': next_cuisine,
                'requested_diet': eff_diet,
                'pending_question': None,
                'expected_answer': None,
                'active_budget': float(budget_val) if budget_val is not None else None,
            })
            return {
                'current_intent': 'ORDER_FOOD',
                'requested_food': next_food,
                'requested_cuisine': next_cuisine,
                'requested_diet': eff_diet,
                'active_budget': float(budget_val) if budget_val is not None else None,
                'pending_question': None,
                'expected_answer': None,
                'last_context': cleared,
                'planned_action': {
                    'intent': 'ORDER_FOOD',
                    'tool_name': 'search_restaurants',
                    'arguments': args,
                },
            }

        # Fast-path 1: user answers a pending budget question or replies with a standalone budget number (e.g. "300", "400").
        # Preserves requested_food, requested_cuisine, and requested_diet from conversation state!
        # Never treat bare recommendation indices ("1".."5") as ₹1–₹5 budgets when recommendations are active,
        # and do not hijack explicit cart/order/menu requests unless a budget question is pending.
        is_budget_pending = last_context.get('pending_question') == 'ask_budget'
        is_bare_selection = (
            bool(re.fullmatch(r'\s*[1-5]\s*', msg_text))
            and bool(last_context.get('recommendations'))
            and not is_budget_pending
        )
        has_action_verb = bool(
            re.search(r'\b(add|remove|delete|cancel|track|place|show\s+my\s+cart|view\s+cart|menu)\b', msg_text, re.IGNORECASE)
        )
        standalone_budget = _extract_budget_from_message(msg_text, allow_standalone=True)
        if (
            standalone_budget is not None
            and not is_bare_selection
            and (is_budget_pending or not has_action_verb)
            and (
                is_budget_pending
                or last_context.get('current_intent') in ('recommend', 'special_recommend', 'ORDER_FOOD')
                or _STANDALONE_NUMBER_PATTERN.match(msg_text)
            )
            and not _is_add_any_food_request(msg_text)
        ):
            req_food = _extract_requested_food(msg_text) or (last_context.get('requested_food') if is_budget_pending or last_context.get('current_intent') == 'ORDER_FOOD' else None)
            req_cuisine = last_context.get('requested_cuisine') or req_food
            req_diet = _extract_requested_diet(msg_text) or (last_context.get('requested_diet') if is_budget_pending or last_context.get('current_intent') == 'ORDER_FOOD' else None)
            eff_diet = req_diet or profile_prefs.get('diet')
            if is_budget_pending and last_context.get('current_intent') == 'special_recommend' and not req_food:
                next_intent = 'special_recommend'
            elif req_food:
                next_intent = 'ORDER_FOOD'
            else:
                next_intent = 'recommend'

            args = {
                'max_total': float(standalone_budget),
                'order_budget': float(standalone_budget),
            }
            if req_food:
                args['query'] = req_food
                args['max_price'] = float(standalone_budget)
            if last_context.get('explicit_city'):
                args['city'] = last_context['explicit_city']
            if eff_diet:
                args['diet'] = eff_diet
            cleared = _clear_stale_recommendations(last_context)
            cleared.update({
                'current_intent': next_intent,
                'active_budget': float(standalone_budget),
                'requested_food': req_food,
                'requested_cuisine': req_cuisine,
                'requested_diet': req_diet,
                'pending_question': None,
                'expected_answer': None,
            })
            return {
                'current_intent': next_intent,
                'active_budget': float(standalone_budget),
                'requested_food': req_food,
                'requested_cuisine': req_cuisine,
                'requested_diet': req_diet,
                'pending_question': None,
                'expected_answer': None,
                'last_context': cleared,
                'planned_action': {
                    'intent': next_intent,
                    'tool_name': 'search_restaurants',
                    'arguments': args,
                },
            }

        # Fast-path 2: user says "anything" / "kuch bhi" / "you choose"
        if _ANYTHING_CHOICE_PATTERN.match(msg_text):
            if last_context.get('recommendations') or last_context.get('last_dishes'):
                return {
                    'current_intent': 'pick_from_context',
                    'planned_action': {'intent': 'pick_from_context', 'tool_name': None, 'arguments': {}},
                }
            if last_context.get('requested_food'):
                raw_b = last_context.get('active_budget')
                budget_d = Decimal(str(raw_b)) if raw_b is not None else None
                return {
                    'status': 'completed',
                    'cards': None,
                    'response': _format_no_match_message(
                        last_context.get('requested_food'),
                        last_context.get('requested_diet') or profile_prefs.get('diet'),
                        budget_d,
                    ),
                }

        # Fast-path 2.5: grounded context references ("add this", "that one", "Add two Masala Dosa", "1, 2")
        # Resolves deterministically against previous MCP results without invoking the LLM.
        if (
            not _SPECIAL_RECOMMEND_PATTERN.search(msg_text)
            and not _is_add_any_food_request(msg_text)
            and _extract_budget_from_message(msg_text) is None
            and (last_context.get('recommendations') or last_context.get('last_dishes') or last_context.get('pending_dish'))
            and _resolve_selection_from_context(msg_text, last_context)
        ):
            return {
                'current_intent': 'select_from_context',
                'planned_action': {'intent': 'select_from_context', 'tool_name': None, 'arguments': {}},
            }

        # Fast-path 3: personalized special recommendation ("Order something special for me")
        # Always ask "What budget do you have in mind?" when no explicit budget is in this message.
        if _SPECIAL_RECOMMEND_PATTERN.search(msg_text):
            explicit_budget = _extract_budget_from_message(msg_text)
            if explicit_budget is None or explicit_budget <= 0:
                cleared = _clear_stale_recommendations(last_context)
                cleared.update({
                    'current_intent': 'special_recommend',
                    'requested_food': None,
                    'requested_cuisine': None,
                    'pending_question': 'ask_budget',
                    'expected_answer': 'budget',
                })
                return {
                    'current_intent': 'special_recommend',
                    'requested_food': None,
                    'requested_cuisine': None,
                    'pending_question': 'ask_budget',
                    'expected_answer': 'budget',
                    'last_context': cleared,
                    'planned_action': {
                        'intent': 'special_recommend',
                        'tool_name': None,
                        'clarification_question': 'What budget do you have in mind?',
                    },
                }
            args = {
                'max_total': float(explicit_budget),
                'order_budget': float(explicit_budget),
            }
            if profile_prefs.get('diet'):
                args['diet'] = profile_prefs['diet']
            return {
                'current_intent': 'special_recommend',
                'active_budget': float(explicit_budget),
                'pending_question': None,
                'expected_answer': None,
                'planned_action': {
                    'intent': 'special_recommend',
                    'tool_name': 'search_restaurants',
                    'arguments': args,
                },
            }

        # Fast-path 4: explicit food/dish order or switch (e.g. "order burger for me", "change burger to pizza",
        # "veg burger under 300", "non-veg burger under 300").
        # Clears stale recommendations so prior generic dishes never contaminate the new food request!
        explicit_food = _extract_requested_food(msg_text)
        explicit_diet = _extract_requested_diet(msg_text)
        explicit_budget = _extract_budget_from_message(msg_text)
        is_food_switch = bool(_CHANGE_FOOD_RE.search(msg_text) or _FOOD_INSTEAD_RE.search(msg_text))
        is_order_food_msg = bool(
            explicit_food
            and (
                is_food_switch
                or _ORDER_VERB_RE.search(msg_text)
                or explicit_budget is not None
            )
            and not _is_add_any_food_request(msg_text)
            and not re.search(r'\b(add\s+to\s+cart|add\s+the|menu\s+of)\b', msg_text, re.IGNORECASE)
        )
        if is_order_food_msg and explicit_food:
            profile_diet = (profile_prefs.get('diet') or '').lower()
            prev_food = last_context.get('requested_food')
            if explicit_diet == 'nonveg' and profile_diet in ('veg', 'jain', 'eggetarian'):
                cleared = _clear_stale_recommendations(last_context)
                cleared.update({
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': explicit_food,
                    'requested_cuisine': explicit_food,
                    'requested_diet': 'nonveg',
                    'pending_question': None,
                    'expected_answer': None,
                })
                if explicit_budget is not None:
                    cleared['active_budget'] = float(explicit_budget)
                return {
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': explicit_food,
                    'requested_cuisine': explicit_food,
                    'requested_diet': 'nonveg',
                    'last_context': cleared,
                    'status': 'completed',
                    'cards': None,
                    'response': (
                        f'Your profile diet is set to {profile_diet}, so I cannot show non-veg {explicit_food}. '
                        f'You can update your diet preference in My Profile or ask for veg {explicit_food}.'
                    ),
                }

            active_budget = (
                float(explicit_budget)
                if explicit_budget is not None
                else last_context.get('active_budget')
            )
            cleared = _clear_stale_recommendations(last_context)
            cleared['current_intent'] = 'ORDER_FOOD'
            cleared['requested_food'] = explicit_food
            cleared['requested_cuisine'] = explicit_food
            if explicit_diet is not None:
                cleared['requested_diet'] = explicit_diet
            elif is_food_switch and prev_food != explicit_food:
                # Preserve diet preference across mid-conversation food switch
                pass
            if active_budget is not None:
                cleared['active_budget'] = float(active_budget)

            # No budget yet -> ask budget while persisting requested_food!
            if active_budget is None:
                cleared['pending_question'] = 'ask_budget'
                cleared['expected_answer'] = 'budget'
                return {
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': explicit_food,
                    'requested_cuisine': explicit_food,
                    'requested_diet': cleared.get('requested_diet'),
                    'pending_question': 'ask_budget',
                    'expected_answer': 'budget',
                    'last_context': cleared,
                    'planned_action': {
                        'intent': 'ORDER_FOOD',
                        'tool_name': None,
                        'clarification_question': 'What budget do you have in mind?',
                    },
                }

            # If budget is set and diet is specified (or user switched food mid-conversation), search immediately!
            resolved_diet = explicit_diet or (cleared.get('requested_diet') if is_food_switch else None) or (profile_prefs.get('diet') if is_food_switch else None)
            matched_cuisine = _match_cuisine(explicit_food)
            if explicit_diet is not None or is_food_switch or matched_cuisine is not None:
                cleared['pending_question'] = None
                cleared['expected_answer'] = None
                args = {
                    'max_total': float(active_budget),
                    'order_budget': float(active_budget),
                }
                if matched_cuisine is not None:
                    args['cuisine'] = matched_cuisine
                    cleared['requested_food'] = None
                    cleared['requested_cuisine'] = matched_cuisine
                else:
                    args['query'] = explicit_food
                    args['max_price'] = float(active_budget)
                if resolved_diet:
                    args['diet'] = resolved_diet
                elif profile_prefs.get('diet'):
                    args['diet'] = profile_prefs['diet']
                if cleared.get('explicit_city'):
                    args['city'] = cleared['explicit_city']
                return {
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': cleared.get('requested_food'),
                    'requested_cuisine': cleared.get('requested_cuisine'),
                    'requested_diet': args.get('diet'),
                    'active_budget': float(active_budget),
                    'pending_question': None,
                    'expected_answer': None,
                    'last_context': cleared,
                    'planned_action': {
                        'intent': 'ORDER_FOOD',
                        'tool_name': 'search_restaurants',
                        'arguments': args,
                    },
                }

            # Otherwise let planner ask veg vs non-veg if desired, with requested_food + budget preserved & stale recs cleared!
            # (Wait: if planner returns search_restaurants directly without diet, decide_action still enforces query=explicit_food!)
            try:
                planned = await intent_planner(state['message'], state.get('messages') or [], state.get('discovered_tools') or [])
                return {
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': explicit_food,
                    'requested_cuisine': explicit_food,
                    'active_budget': float(active_budget),
                    'last_context': cleared,
                    'planned_action': planned,
                }
            except AgentError as exc:
                return {'status': 'error', 'error': exc.to_dict(), 'response': exc.message}
            except Exception as exc:
                return {
                    'status': 'error',
                    'error': {'code': 'LLM_ERROR', 'message': f'Could not process request: {type(exc).__name__}'},
                    'response': 'I am having trouble understanding that right now. Please try again.',
                }

        try:
            planned = await intent_planner(state['message'], state.get('messages') or [], state.get('discovered_tools') or [])
            return {'planned_action': planned}
        except AgentError as exc:
            return {'status': 'error', 'error': exc.to_dict(), 'response': exc.message}
        except Exception as exc:
            return {
                'status': 'error',
                'error': {'code': 'LLM_ERROR', 'message': f'Could not process request: {type(exc).__name__}'},
                'response': 'I am having trouble understanding that right now. Please try again.',
            }

    async def decide_action(state: AgentState) -> dict[str, Any]:
        if state.get('status') == 'error':
            return {}
        if state.get('status') == 'completed' and state.get('response'):
            return {}
        last_context = dict(state.get('last_context') or {})
        msg_text = state.get('message', '')
        planned = state.get('planned_action') or {}

        # Module 14: "show another" cycles through real grounded recommendations without re-searching
        if planned.get('intent') == 'show_another':
            candidates = list(last_context.get('recommendations') or [])
            if not candidates and last_context.get('last_dishes'):
                candidates = [
                    {
                        'dish_id': d['id'], 'dish_name': d.get('name', 'Dish'),
                        'restaurant_id': d.get('restaurant_id', ''), 'restaurant_name': d.get('restaurant_name', ''),
                        'veg_type': d.get('veg_type', ''), 'price': d.get('price'),
                        'rating': d.get('rating'), 'eta_minutes': d.get('eta_minutes'),
                        'items': [{
                            'dish_id': d['id'], 'dish_name': d.get('name', 'Dish'),
                            'restaurant_id': d.get('restaurant_id', ''), 'restaurant_name': d.get('restaurant_name', ''),
                            'veg_type': d.get('veg_type', ''), 'price': d.get('price'),
                            'rating': d.get('rating'), 'eta_minutes': d.get('eta_minutes'), 'quantity': 1,
                        }],
                    }
                    for d in last_context['last_dishes'] if d.get('id')
                ]
            if len(candidates) <= 1:
                return {
                    'status': 'completed',
                    'cards': None,
                    'response': 'There are no other matching options from the previous search. Try a different dish, cuisine, or budget.',
                }
            next_idx = (int(last_context.get('shown_rec_index') or 0) + 1) % len(candidates)
            pick_rec = candidates[next_idx]
            it = (pick_rec.get('items') or [pick_rec])[0]
            price_text = _fmt_inr(it['price']) if it.get('price') is not None else ''
            summary = (
                f'Another option: {it["dish_name"]} from {it.get("restaurant_name", "the restaurant")}'
                f'{f" for {price_text}" if price_text else ""}. Would you like me to add it to your cart?'
            )
            updated_ctx = dict(last_context)
            updated_ctx['shown_rec_index'] = next_idx
            updated_ctx['pending_dish'] = it
            updated_ctx['pending_question'] = 'confirm_add_dish'
            updated_ctx['expected_answer'] = 'yes_no'
            return {
                'status': 'awaiting_approval',
                'pending_dish': it,
                'last_context': updated_ctx,
                'cards': _recommendation_cards([pick_rec]),
                'pending_approval': {
                    'tool_name': 'add_to_cart',
                    'arguments': {'dish_id': it['dish_id'], 'quantity': 1},
                    'summary': summary,
                },
                'planned_action': {'tool_name': 'add_to_cart', 'arguments': {'dish_id': it['dish_id'], 'quantity': 1}},
                'response': summary,
            }

        # Scenario 4: "Anything" -> pick best existing dish within active_budget WITHOUT re-searching!
        if planned.get('intent') == 'pick_from_context' or (
            _ANYTHING_CHOICE_PATTERN.match(msg_text)
            and (last_context.get('recommendations') or last_context.get('last_dishes'))
        ):
            raw_budget = state.get('active_budget') or last_context.get('active_budget')
            budget = Decimal(str(raw_budget)) if raw_budget is not None else None
            chosen = _pick_best_existing_dish(last_context, budget)
            if not chosen:
                budget_text = f' within {_fmt_inr(budget)}' if budget is not None else ''
                return {
                    'status': 'completed',
                    'response': f'I could not find a suitable dish{budget_text} from the previous results.',
                }
            price_text = _fmt_inr(chosen['price']) if chosen.get('price') is not None else ''
            summary = (
                f'I recommend {chosen["dish_name"]} from {chosen["restaurant_name"]}'
                f'{f" for {price_text}" if price_text else ""}. Should I add it to your cart?'
            )
            updated_ctx = dict(last_context)
            updated_ctx['pending_question'] = 'confirm_add_dish'
            updated_ctx['expected_answer'] = 'yes_no'
            updated_ctx['pending_dish'] = chosen
            updated_ctx['current_intent'] = 'confirm_add_dish'
            if budget is not None:
                updated_ctx['active_budget'] = float(budget)
            return {
                'status': 'awaiting_approval',
                'current_intent': 'confirm_add_dish',
                'pending_question': 'confirm_add_dish',
                'expected_answer': 'yes_no',
                'pending_dish': chosen,
                'last_context': updated_ctx,
                'cards': {
                    'mode': 'recommendations',
                    'dishes': [{
                        'id': chosen['dish_id'],
                        'name': chosen['dish_name'],
                        'restaurant_id': chosen.get('restaurant_id', ''),
                        'restaurant_name': chosen.get('restaurant_name', ''),
                        'price': chosen.get('price'),
                        'veg_type': chosen.get('veg_type', ''),
                        'rating': chosen.get('rating'),
                        'eta_minutes': chosen.get('eta_minutes'),
                    }],
                },
                'pending_approval': {
                    'tool_name': 'add_to_cart',
                    'arguments': {'dish_id': chosen['dish_id'], 'quantity': 1},
                    'summary': summary,
                },
                'planned_action': {
                    'tool_name': 'add_to_cart',
                    'arguments': {'dish_id': chosen['dish_id'], 'quantity': 1},
                },
                'response': summary,
            }

        # Deterministic "remove it" / "add one more" from last_context
        if _REMOVE_IT_PATTERN.search(msg_text) and last_context.get('last_dish_id'):
            return {
                'planned_action': {'tool_name': 'remove_from_cart', 'arguments': {'dish_id': last_context['last_dish_id']}},
                'pending_approval': {
                    'tool_name': 'remove_from_cart',
                    'arguments': {'dish_id': last_context['last_dish_id']},
                    'summary': f'Confirm removing dish {last_context["last_dish_id"]} from your cart?',
                },
                'status': 'awaiting_approval',
            }

        if _ADD_ONE_MORE_PATTERN.search(msg_text) and last_context.get('last_dish_id'):
            return {
                'planned_action': {'tool_name': 'add_to_cart', 'arguments': {'dish_id': last_context['last_dish_id'], 'quantity': 1}},
                'pending_approval': {
                    'tool_name': 'add_to_cart',
                    'arguments': {'dish_id': last_context['last_dish_id'], 'quantity': 1},
                    'summary': f'Confirm adding 1 more of dish {last_context["last_dish_id"]} to your cart?',
                },
                'status': 'awaiting_approval',
            }

        # Deterministic "add any" resolver when previous grounded dishes exist:
        # Never hijack fresh "add any food under 300" searches that include a dish keyword or budget!
        if (
            _ADD_ANY_PATTERN.search(msg_text)
            and not _is_add_any_food_request(msg_text)
            and _extract_budget_from_message(msg_text) is None
        ):
            chosen = _pick_best_existing_dish(
                last_context,
                Decimal(str(last_context['active_budget'])) if last_context.get('active_budget') else None,
            )
            if chosen and chosen.get('dish_id'):
                return {
                    'planned_action': {
                        'intent': 'add_any_authorized',
                        'tool_name': 'add_to_cart',
                        'arguments': {'dish_id': chosen['dish_id'], 'quantity': 1},
                        'chosen_dish': chosen,
                    },
                }

        # Deterministic cancel/track shortcuts so "cancel my order" / "cancel all orders" never hit dead ends.
        msg_low = msg_text.strip().lower()
        explicit_ref = re.search(r'\b(tg-[a-f0-9]{6,12})\b', msg_low, re.IGNORECASE)
        if re.search(r'\bcancel\s+all\s+orders?\b', msg_low):
            cancel_args = {'order_id': last_context['last_order_id']} if last_context.get('last_order_id') else {}
            summary = (
                'For safety, orders must be cancelled one at a time. '
                'Confirm cancelling your most recent eligible order?'
            )
            return {
                'planned_action': {'tool_name': 'cancel_order', 'arguments': cancel_args},
                'pending_approval': {
                    'tool_name': 'cancel_order',
                    'arguments': cancel_args,
                    'summary': summary,
                },
                'status': 'awaiting_approval',
            }
        if (
            re.search(r'\b(cancel\s+(?:my\s+|the\s+|last\s+)?order|mera\s+order\s+cancel)\b', msg_low)
            and not explicit_ref
            and (not planned.get('tool_name') or planned.get('tool_name') == 'cancel_order')
        ):
            cancel_args = dict(planned.get('arguments') or {})
            if not cancel_args.get('order_id') and last_context.get('last_order_id'):
                cancel_args['order_id'] = last_context['last_order_id']
            return {
                'planned_action': {'tool_name': 'cancel_order', 'arguments': cancel_args},
                'pending_approval': {
                    'tool_name': 'cancel_order',
                    'arguments': cancel_args,
                    'summary': (
                        f'Confirm cancelling order {cancel_args["order_id"]}?'
                        if cancel_args.get('order_id')
                        else 'Confirm cancelling your latest eligible order (PLACED or ACCEPTED)?'
                    ),
                },
                'status': 'awaiting_approval',
            }

        # Deterministic selection resolver from previous grounded recommendations/dishes
        selected = _resolve_selection_from_context(msg_text, last_context)
        if selected:
            rest_ids = {s.get('restaurant_id') for s in selected if s.get('restaurant_id')}
            if len(rest_ids) > 1:
                choices = ', '.join(
                    f'{s["dish_name"]} ({s.get("restaurant_name") or s.get("restaurant_id")})'
                    for s in selected
                )
                return {
                    'status': 'clarification_needed',
                    'response': (
                        f'These dishes are from different restaurants: {choices}. '
                        'Because a cart can only contain dishes from one restaurant, which restaurant would you like to choose?'
                    ),
                }
            if len(selected) == 1:
                item = selected[0]
                return {
                    'planned_action': {'tool_name': 'add_to_cart', 'arguments': {'dish_id': item['dish_id'], 'quantity': item['quantity']}},
                    'pending_approval': {
                        'tool_name': 'add_to_cart',
                        'arguments': {'dish_id': item['dish_id'], 'quantity': item['quantity']},
                        'summary': f'Confirm adding {item["dish_name"]} (x{item["quantity"]}) to your cart?',
                    },
                    'status': 'awaiting_approval',
                }
            names = ' + '.join(s['dish_name'] for s in selected)
            return {
                'planned_action': {'tool_name': 'add_to_cart_batch', 'arguments': {'items': [{'dish_id': s['dish_id'], 'quantity': s['quantity']} for s in selected]}},
                'pending_approval': {
                    'tool_name': 'add_to_cart_batch',
                    'arguments': {'items': [{'dish_id': s['dish_id'], 'quantity': s['quantity']} for s in selected]},
                    'summary': f'Confirm adding {names} to your cart?',
                },
                'status': 'awaiting_approval',
            }

        tool_name = planned.get('tool_name')

        if not tool_name:
            question = sanitize_text(
                planned.get('clarification_question') or 'Could you tell me what kind of food you are looking for?'
            )
            if re.search(r'(what|which|your|enter|share|tell).*budget|budget.*mind', question, re.IGNORECASE):
                preserved_intent = state.get('current_intent') or planned.get('intent') or 'recommend'
                updated_ctx = dict(last_context)
                updated_ctx['pending_question'] = 'ask_budget'
                updated_ctx['expected_answer'] = 'budget'
                updated_ctx['current_intent'] = preserved_intent
                if state.get('requested_food'):
                    updated_ctx['requested_food'] = state['requested_food']
                    updated_ctx['requested_cuisine'] = state.get('requested_cuisine') or state['requested_food']
                return {
                    'status': 'clarification_needed',
                    'current_intent': preserved_intent,
                    'pending_question': 'ask_budget',
                    'expected_answer': 'budget',
                    'last_context': updated_ctx,
                    'response': question,
                }
            if _ASK_DIET_RE.search(question):
                req_food = state.get('requested_food') or _extract_requested_food(msg_text) or last_context.get('requested_food')
                req_cuisine = state.get('requested_cuisine') or req_food or last_context.get('requested_cuisine')
                preserved_budget = state.get('active_budget') or last_context.get('active_budget')
                updated_ctx = _clear_stale_recommendations(last_context)
                updated_ctx['pending_question'] = 'ask_diet'
                updated_ctx['expected_answer'] = 'diet'
                updated_ctx['current_intent'] = 'ORDER_FOOD'
                if req_food:
                    updated_ctx['requested_food'] = req_food
                if req_cuisine:
                    updated_ctx['requested_cuisine'] = req_cuisine
                if preserved_budget is not None:
                    updated_ctx['active_budget'] = float(preserved_budget)
                return {
                    'status': 'clarification_needed',
                    'current_intent': 'ORDER_FOOD',
                    'requested_food': req_food,
                    'requested_cuisine': req_cuisine,
                    'active_budget': float(preserved_budget) if preserved_budget is not None else None,
                    'pending_question': 'ask_diet',
                    'expected_answer': 'diet',
                    'last_context': updated_ctx,
                    'response': question,
                }
            if re.search(r'\b(show\s+my\s+orders|my\s+orders|order\s+history|track\s+my\s+(?:last\s+)?order)\b', msg_text, re.IGNORECASE):
                return {'planned_action': {'intent': 'orders', 'tool_name': 'list_orders', 'arguments': {'limit': 5}}, 'last_context': last_context}
            return {'status': 'clarification_needed', 'response': question}

        if not validate_tool_name(tool_name, state.get('discovered_tools') or []):
            return {
                'status': 'error',
                'error': {'code': 'UNKNOWN_TOOL', 'message': f'Tool "{tool_name}" is not available.'},
                'response': 'That action is not currently available.',
            }

        args = normalize_tool_arguments(planned.get('arguments') or {})
        if tool_name == 'get_menu' and 'restaurant_id' in args:
            args['restaurant_id'] = _resolve_restaurant_id(args['restaurant_id'], last_context)
        if tool_name in ('track_order', 'cancel_order') and not args.get('order_id'):
            if last_context.get('last_order_id'):
                args['order_id'] = last_context['last_order_id']
            elif tool_name == 'track_order':
                tool_name = 'list_orders'
                planned['tool_name'] = 'list_orders'
                args = {'limit': 5}
        if tool_name == 'search_restaurants':
            if args.get('city'):
                last_context['explicit_city'] = args['city']
            # Ensure explicit requested_food in this turn is always passed as query (unless cuisine search is active)
            turn_food = state.get('requested_food') or _extract_requested_food(msg_text)
            if turn_food and not args.get('query') and not args.get('cuisine'):
                args['query'] = turn_food
            if args.get('query'):
                q_food = str(args['query']).strip().lower()
                if last_context.get('requested_food') and last_context['requested_food'] != q_food:
                    last_context = _clear_stale_recommendations(last_context)
                last_context['requested_food'] = q_food
                last_context['requested_cuisine'] = q_food
            elif re.search(r'\brestaurants?\b', msg_text, re.IGNORECASE):
                # Fresh generic restaurant search clears any prior dish constraint
                last_context.pop('requested_food', None)
                last_context.pop('requested_cuisine', None)
                last_context.pop('requested_diet', None)
            if args.get('diet'):
                last_context['requested_diet'] = args['diet']
            if _is_recommendation_request(msg_text, planned, last_context) or _is_add_any_food_request(msg_text):
                if args.get('max_total') is None and args.get('max_price') is None:
                    extracted_budget = _extract_budget_from_message(msg_text, allow_standalone=True)
                    if extracted_budget is not None:
                        args['max_total'] = float(extracted_budget)
                if args.get('max_total') is not None:
                    last_context['active_budget'] = float(args['max_total'])
                    if args.get('query') and args.get('max_price') is None:
                        args['max_price'] = float(args['max_total'])
        planned['arguments'] = args

        if requires_approval(tool_name):
            return {
                'planned_action': planned,
                'pending_approval': {
                    'tool_name': tool_name,
                    'arguments': args,
                    'summary': f'Please confirm to execute "{tool_name}".',
                },
                'status': 'awaiting_approval',
            }

        if state.get('tool_calls_count', 0) >= state.get('max_tool_calls', 6):
            return {
                'status': 'error',
                'error': {'code': 'TOOL_LIMIT_EXCEEDED', 'message': 'Maximum tool calls reached for this turn.'},
                'response': 'I reached the step limit for this turn. Please rephrase or ask a follow-up.',
            }

        return {'planned_action': planned, 'last_context': last_context}

    async def call_mcp_tool(state: AgentState) -> dict[str, Any]:
        planned = state.get('planned_action') or {}
        tool_name = planned['tool_name']
        args = planned.get('arguments') or {}
        trace = list(state.get('tool_trace') or [])
        last_context = dict(state.get('last_context') or {})

        start = time.monotonic()
        try:
            result = await tool_caller(tool_name, args)
            duration_ms = int((time.monotonic() - start) * 1000)
            ok = bool(result.get('ok', False)) if isinstance(result, dict) else False
            logger.info(
                'agent_mcp_call msg=%r tool=%s city=%r diet=%r args=%r ok=%s',
                state.get('message'),
                tool_name,
                args.get('city'),
                args.get('diet'),
                redact_args(args),
                ok,
            )
            trace.append({
                'tool': tool_name,
                'status': 'success' if ok else 'error',
                'duration_ms': duration_ms,
                'input_summary': redact_args(args),
                'output_summary': 'ok' if ok else str((result.get('error') or {}).get('code', 'error')),
            })
            calls_count = state.get('tool_calls_count', 0) + 1

            # End-to-end "add any food under <budget>" flow:
            # search_restaurants -> get_menu -> add_to_cart -> view_cart via MCP!
            if ok and tool_name == 'search_restaurants' and _is_add_any_food_request(state.get('message', '')):
                rests = (result.get('data') or {}).get('restaurants') or []
                raw_budget = args.get('max_total') or args.get('max_price')
                budget = Decimal(str(raw_budget)) if raw_budget is not None else _extract_budget_from_message(state.get('message', ''))
                chosen_dish = None
                chosen_rest = None
                for r in rests:
                    for d in r.get('matched_dishes') or []:
                        if d.get('id') and d.get('price') is not None:
                            if budget is None or Decimal(str(d['price'])) <= budget:
                                chosen_dish = d
                                chosen_rest = r
                                break
                    if chosen_dish:
                        break

                if chosen_dish and chosen_rest:
                    menu_res = await tool_caller('get_menu', {'restaurant_id': chosen_rest['id'], 'limit': 10})
                    calls_count += 1
                    trace.append({
                        'tool': 'get_menu',
                        'status': 'success' if menu_res.get('ok') else 'error',
                        'duration_ms': 0,
                        'input_summary': {'restaurant_id': chosen_rest['id']},
                        'output_summary': 'ok' if menu_res.get('ok') else 'error',
                    })

                    add_res = await tool_caller('add_to_cart', {'dish_id': chosen_dish['id'], 'quantity': 1})
                    calls_count += 1
                    trace.append({
                        'tool': 'add_to_cart',
                        'status': 'success' if add_res.get('ok') else 'error',
                        'duration_ms': 0,
                        'input_summary': {'dish_id': chosen_dish['id'], 'quantity': 1},
                        'output_summary': 'ok' if add_res.get('ok') else str((add_res.get('error') or {}).get('code', 'error')),
                    })
                    if not add_res.get('ok'):
                        return {'latest_tool_result': add_res, 'tool_trace': trace, 'tool_calls_count': calls_count}

                    cart_res = await tool_caller('view_cart', {})
                    calls_count += 1
                    trace.append({
                        'tool': 'view_cart',
                        'status': 'success' if cart_res.get('ok') else 'error',
                        'duration_ms': 0,
                        'input_summary': {},
                        'output_summary': 'ok' if cart_res.get('ok') else 'error',
                    })
                    planned['intent'] = 'add_any_completed'
                    planned['added_dish'] = {
                        'dish_name': sanitize_text(chosen_dish['name']),
                        'restaurant_name': sanitize_text(chosen_rest['name']),
                        'price': chosen_dish['price'],
                    }
                    updated_ctx = _merge_search_context(last_context, rests)
                    updated_ctx['last_restaurant_id'] = chosen_rest['id']
                    updated_ctx['last_dish_id'] = chosen_dish['id']
                    return {
                        'planned_action': planned,
                        'last_context': updated_ctx,
                        'latest_tool_result': cart_res if cart_res.get('ok') else add_res,
                        'tool_trace': trace,
                        'tool_calls_count': calls_count,
                    }

            # End-to-end "add any" (when dish was resolved from previous context):
            # add_to_cart -> view_cart via MCP!
            if ok and tool_name == 'add_to_cart' and planned.get('intent') == 'add_any_authorized':
                cart_res = await tool_caller('view_cart', {})
                calls_count += 1
                trace.append({
                    'tool': 'view_cart',
                    'status': 'success' if cart_res.get('ok') else 'error',
                    'duration_ms': 0,
                    'input_summary': {},
                    'output_summary': 'ok' if cart_res.get('ok') else 'error',
                })
                chosen = planned.get('chosen_dish') or {}
                planned['intent'] = 'add_any_completed'
                planned['added_dish'] = {
                    'dish_name': sanitize_text(chosen.get('dish_name', '')),
                    'restaurant_name': sanitize_text(chosen.get('restaurant_name', '')),
                }
                if chosen.get('dish_id'):
                    last_context['last_dish_id'] = chosen['dish_id']
                if chosen.get('restaurant_id'):
                    last_context['last_restaurant_id'] = chosen['restaurant_id']
                return {
                    'planned_action': planned,
                    'last_context': last_context,
                    'latest_tool_result': cart_res if cart_res.get('ok') else result,
                    'tool_trace': trace,
                    'tool_calls_count': calls_count,
                }

            # Persist restaurant/dish context cleanly from search_restaurants
            if ok and tool_name == 'search_restaurants':
                rests = (result.get('data') or {}).get('restaurants') or []
                last_context = _merge_search_context(last_context, rests)
                if args.get('max_total') is not None:
                    last_context['active_budget'] = float(args['max_total'])
                if args.get('city'):
                    last_context['explicit_city'] = args['city']

                # For recommendation turns, also call get_menu on the top matching restaurant
                # to verify actual live menu dishes within budget (when MCP caller supports get_menu).
                if rests and _is_recommendation_request(state.get('message', ''), planned, last_context):
                    top_rest = rests[0]
                    if top_rest.get('id'):
                        menu_args: dict[str, Any] = {'restaurant_id': top_rest['id'], 'limit': 10}
                        if args.get('query'):
                            menu_args['query'] = args['query']
                        if args.get('max_price') is not None:
                            menu_args['max_price'] = args['max_price']
                        if args.get('max_total') is not None:
                            menu_args['max_total'] = args['max_total']
                        if args.get('order_budget') is not None:
                            menu_args['order_budget'] = args['order_budget']
                        if args.get('diet'):
                            menu_args['diet'] = args['diet']
                        menu_res = await tool_caller('get_menu', menu_args)
                        calls_count += 1
                        m_ok = bool(isinstance(menu_res, dict) and menu_res.get('ok'))
                        trace.append({
                            'tool': 'get_menu',
                            'status': 'success' if m_ok else 'error',
                            'duration_ms': 0,
                            'input_summary': {'restaurant_id': top_rest['id']},
                            'output_summary': 'ok' if m_ok else str((menu_res.get('error') or {}).get('code', 'error') if isinstance(menu_res, dict) else 'error'),
                        })
                        if m_ok and (menu_res.get('data') or {}).get('dishes'):
                            # Merge verified menu dishes into top restaurant without losing others
                            verified = (menu_res.get('data') or {}).get('dishes') or []
                            existing_ids = {d.get('id') for d in (top_rest.get('matched_dishes') or [])}
                            merged_dishes = list(top_rest.get('matched_dishes') or [])
                            for vd in verified:
                                if vd.get('id') and vd['id'] not in existing_ids:
                                    merged_dishes.append(vd)
                            top_rest['matched_dishes'] = merged_dishes
                            last_context = _merge_search_context(last_context, rests)

            return {
                'last_context': last_context,
                'latest_tool_result': result,
                'tool_trace': trace,
                'tool_calls_count': calls_count,
            }
        except AgentError as exc:
            duration_ms = int((time.monotonic() - start) * 1000)
            trace.append({
                'tool': tool_name,
                'status': 'error',
                'duration_ms': duration_ms,
                'input_summary': redact_args(args),
                'output_summary': exc.code,
            })
            return {
                'tool_trace': trace,
                'status': 'error',
                'error': exc.to_dict(),
                'response': exc.message,
            }
        except Exception as exc:
            duration_ms = int((time.monotonic() - start) * 1000)
            logger.exception('agent_tool_call_unhandled_error tool=%s', tool_name)
            trace.append({
                'tool': tool_name,
                'status': 'error',
                'duration_ms': duration_ms,
                'input_summary': redact_args(args),
                'output_summary': type(exc).__name__,
            })
            return {
                'tool_trace': trace,
                'status': 'error',
                'error': {'code': 'TOOL_EXECUTION_ERROR', 'message': f'Could not execute "{tool_name}".'},
                'response': 'I hit a snag while running that action. Please try again.',
            }

    async def validate_tool_result(state: AgentState) -> dict[str, Any]:
        if state.get('status') == 'error':
            return {}
        result = state.get('latest_tool_result') or {}
        if not result.get('ok', False):
            err = result.get('error') or {}
            msg = sanitize_text(err.get('message') or 'The requested action could not be completed.')
            return {'status': 'error', 'error': err, 'response': msg}
        return {}

    async def check_pending_approval(state: AgentState) -> dict[str, Any]:
        pending = state.get('pending_approval')
        if pending:
            return {
                'status': 'awaiting_approval',
                'response': sanitize_text(state.get('response') or pending.get('summary') or 'Please confirm before I proceed.'),
            }
        return {}

    async def generate_response(state: AgentState) -> dict[str, Any]:
        if state.get('response'):
            return {'response': sanitize_text(state['response'])}
        result = state.get('latest_tool_result') or {}
        data = result.get('data') or {}
        planned = state.get('planned_action') or {}
        tool_name = planned.get('tool_name')
        last_context = dict(state.get('last_context') or {})

        if planned.get('intent') == 'add_any_completed':
            added = planned.get('added_dish') or {}
            items = data.get('items') or []
            total = data.get('total', 0)
            rest_name = sanitize_text(data.get('restaurant_name') or added.get('restaurant_name') or 'the restaurant')
            item_desc = sanitize_text(added.get('dish_name') or (items[-1]['name'] if items else 'dish'))
            qty = items[-1]['quantity'] if items else 1
            return {
                'status': 'completed',
                'response': (
                    f'Added {item_desc} (x{qty}) from {rest_name} to your cart. '
                    f'Cart total: ₹{total} ({len(items)} item(s)).'
                ),
            }

        if tool_name == 'search_restaurants':
            p_args = planned.get('arguments') or {}
            active_query = p_args.get('query') or (state.get('requested_food') if (planned.get('intent') or '').upper() == 'ORDER_FOOD' and not p_args.get('cuisine') else None)
            active_cuisine = p_args.get('cuisine')
            active_label = active_query or active_cuisine
            strict_diet = p_args.get('diet') or state.get('requested_diet')
            raw_rests = data.get('restaurants') or []
            rests = _filter_restaurants_strict(
                raw_rests,
                query=active_query,
                strict_diet='nonveg' if strict_diet == 'nonveg' else None,
            )
            is_rec = _is_recommendation_request(state.get('message', ''), planned, last_context)
            raw_budget = (
                p_args.get('max_price')
                or p_args.get('max_total')
                or state.get('active_budget')
                or last_context.get('active_budget')
            )
            budget = (
                Decimal(str(raw_budget))
                if raw_budget is not None
                else _extract_budget_from_message(state.get('message', ''), allow_standalone=True)
            )
            if not rests:
                if active_label or is_rec:
                    last_context = _clear_stale_recommendations(last_context)
                    last_context['current_intent'] = 'ORDER_FOOD' if active_label else 'recommend'
                    last_context['pending_question'] = 'choose_category'
                    last_context['expected_answer'] = 'food_or_category'
                    if active_query:
                        last_context['requested_food'] = active_query
                        last_context['requested_cuisine'] = active_query
                    elif active_cuisine:
                        last_context['requested_food'] = None
                        last_context['requested_cuisine'] = active_cuisine
                    if strict_diet:
                        last_context['requested_diet'] = strict_diet
                    if budget is not None:
                        last_context['active_budget'] = float(budget)
                    return {
                        'status': 'completed',
                        'recommendations': [],
                        'last_context': last_context,
                        'cards': None,
                        'response': (
                            _format_no_match_message(active_label, strict_diet, budget, search_meta=data.get('search_meta'))
                            if active_label
                            else 'I could not find any suitable dish or combination within your budget and profile restrictions.'
                        ),
                    }
                return {
                    'status': 'completed',
                    'cards': None,
                    'response': 'I could not find any matching dishes for your filters and profile restrictions.',
                }
            if is_rec:
                raw_budget = (
                    (planned.get('arguments') or {}).get('max_total')
                    or (planned.get('arguments') or {}).get('max_price')
                    or state.get('active_budget')
                    or last_context.get('active_budget')
                )
                budget = (
                    Decimal(str(raw_budget))
                    if raw_budget is not None
                    else _extract_budget_from_message(state.get('message', ''), allow_standalone=True)
                )

                # Special recommendation reply (e.g. "Order something special for me" -> "400"):
                # pick the single best dish and ask directly for add-to-cart confirmation.
                is_special = (
                    (planned.get('intent') or '').lower() == 'special_recommend'
                    or state.get('current_intent') == 'special_recommend'
                )
                if is_special:
                    chosen = _pick_single_special_dish(rests, budget)
                    if not chosen:
                        budget_text = f' within {_fmt_inr(budget)}' if budget is not None else ''
                        last_context['current_intent'] = 'recommend'
                        last_context['pending_question'] = None
                        last_context['expected_answer'] = None
                        if budget is not None:
                            last_context['active_budget'] = float(budget)
                        last_context['recommendations'] = []
                        return {
                            'status': 'completed',
                            'recommendations': [],
                            'last_context': last_context,
                            'cards': None,
                            'response': f'I could not find any suitable dish{budget_text} matching your profile restrictions.',
                        }
                    price_text = _fmt_inr(chosen['price'])
                    summary = (
                        f'I recommend {chosen["dish_name"]} from {chosen["restaurant_name"]} '
                        f'for {price_text}. Would you like me to add it to your cart?'
                    )
                    last_context['current_intent'] = 'confirm_add_dish'
                    last_context['pending_question'] = 'confirm_add_dish'
                    last_context['expected_answer'] = 'yes_no'
                    last_context['pending_dish'] = chosen
                    if budget is not None:
                        last_context['active_budget'] = float(budget)
                    rec_item = [{
                        'index': 1,
                        'type': 'single',
                        'dish_id': chosen['dish_id'],
                        'dish_name': chosen['dish_name'],
                        'restaurant_id': chosen['restaurant_id'],
                        'restaurant_name': chosen['restaurant_name'],
                        'veg_type': chosen['veg_type'],
                        'jain_friendly': chosen['jain_friendly'],
                        'allergens': chosen['allergens'],
                        'price': chosen['price'],
                        'rating': chosen['rating'],
                        'eta_minutes': chosen['eta_minutes'],
                        'items': [chosen],
                    }]
                    last_context['recommendations'] = rec_item
                    return {
                        'status': 'awaiting_approval',
                        'current_intent': 'confirm_add_dish',
                        'pending_question': 'confirm_add_dish',
                        'expected_answer': 'yes_no',
                        'pending_dish': chosen,
                        'recommendations': rec_item,
                        'last_context': last_context,
                        'cards': _recommendation_cards(rec_item),
                        'pending_approval': {
                            'tool_name': 'add_to_cart',
                            'arguments': {'dish_id': chosen['dish_id'], 'quantity': 1},
                            'summary': summary,
                        },
                        'response': summary,
                    }

                rec_lines, rec_items, top_reason = _build_dish_recommendations(rests, budget)
                if not rec_lines:
                    budget_text = f' within {_fmt_inr(budget)}' if budget is not None else ''
                    last_context['current_intent'] = 'recommend'
                    last_context['pending_question'] = None
                    last_context['expected_answer'] = None
                    if budget is not None:
                        last_context['active_budget'] = float(budget)
                    last_context['recommendations'] = []
                    return {
                        'status': 'completed',
                        'recommendations': [],
                        'last_context': last_context,
                        'cards': None,
                        'response': f'I could not find any suitable dish or combination{budget_text} matching your profile restrictions.',
                    }
                header = (
                    f'Here are top dishes and combos within {_fmt_inr(budget)}:'
                    if budget is not None
                    else 'Here are top dish recommendations for you:'
                )
                last_context['current_intent'] = 'recommend'
                last_context['pending_question'] = None
                last_context['expected_answer'] = None
                if budget is not None:
                    last_context['active_budget'] = float(budget)
                last_context['recommendations'] = rec_items
                return {
                    'status': 'completed',
                    'recommendations': rec_items,
                    'last_context': last_context,
                    'cards': _recommendation_cards(rec_items),
                    'response': (
                        f'{header}\n'
                        + '\n'.join(rec_lines)
                        + f'\n\n{top_reason}\n'
                        + 'Would you like me to add any of these to your cart?'
                    ),
                }
            names = ', '.join(sanitize_text(r['name']) for r in rests[:5])
            return {
                'status': 'completed',
                'cards': {'mode': 'restaurants', 'restaurants': rests[:5]},
                'response': f'I found {len(rests)} matching restaurant(s): {names}.',
            }
        if tool_name == 'get_menu':
            dishes = data.get('dishes') or []
            if not data.get('is_open', True):
                return {'status': 'completed', 'cards': None, 'response': f'{sanitize_text(data.get("restaurant_name", "This restaurant"))} is currently closed.'}
            return {
                'status': 'completed',
                'cards': {
                    'mode': 'menu',
                    'restaurant_id': data.get('restaurant_id', ''),
                    'restaurant_name': sanitize_text(data.get('restaurant_name', '')),
                    'dishes': dishes[:10],
                },
                'response': f'Found {len(dishes)} eligible dish(es) on the menu.',
            }
        if tool_name == 'view_cart':
            items = data.get('items') or []
            p_intent = (planned.get('intent') or '').lower()
            if p_intent == 'budget_status':
                prof_b = _fmt_inr(data.get('profile_budget', 0))
                ord_b = _fmt_inr(data['order_budget']) if data.get('order_budget') is not None else 'Default'
                eff_b = _fmt_inr(data.get('effective_budget', 0))
                rem_b = _fmt_inr(data.get('budget_remaining', 0))
                tot_b = _fmt_inr(data.get('total', 0))
                return {
                    'status': 'completed',
                    'response': (
                        f'Budget status: Effective budget {eff_b} (Profile: {prof_b}, Order: {ord_b}). '
                        f'Cart total: {tot_b}. Remaining budget: {rem_b}.'
                    ),
                }
            if p_intent == 'remove_last_item':
                if not items:
                    return {'status': 'completed', 'response': 'Your cart is already empty.'}
                last_it = items[-1]
                summary = f'Confirm removing {sanitize_text(last_it.get("name", "item"))} (x{last_it.get("quantity", 1)}) from your cart?'
                return {
                    'status': 'awaiting_approval',
                    'pending_approval': {
                        'tool_name': 'remove_from_cart',
                        'arguments': {'dish_id': last_it['dish_id']},
                        'summary': summary,
                    },
                    'response': summary,
                }
            if p_intent == 'cap_cart_budget':
                target = Decimal(str(planned.get('target_budget') or 0))
                cur_total = Decimal(str(data.get('total', 0)))
                if cur_total <= target:
                    summary = (
                        f'Your cart total ({_fmt_inr(cur_total)}) is already under {_fmt_inr(target)}. '
                        f'Confirm setting your order budget to {_fmt_inr(target)}?'
                    )
                    return {
                        'status': 'awaiting_approval',
                        'pending_approval': {
                            'tool_name': 'set_order_budget',
                            'arguments': {'order_budget': float(target)},
                            'summary': summary,
                        },
                        'response': summary,
                    }
                diff = cur_total - target
                item_names = ', '.join(
                    f'{sanitize_text(i.get("name", "item"))} ({_fmt_inr(i.get("line_total", 0))})'
                    for i in items
                )
                return {
                    'status': 'clarification_needed',
                    'response': (
                        f'Your cart total is {_fmt_inr(cur_total)}, which is {_fmt_inr(diff)} over {_fmt_inr(target)}. '
                        f'I will not remove items automatically. Current items: {item_names}. '
                        'Which item would you like to remove, or should we keep the current budget?'
                    ),
                }
            if not items:
                return {'status': 'completed', 'response': 'Your cart is currently empty.'}
            summary_items = ', '.join(f'{sanitize_text(i.get("name", "Dish"))} x{i.get("quantity", 1)}' for i in items[:5])
            return {'status': 'completed', 'response': f'Your cart has {len(items)} item(s): {summary_items}. Total: {_fmt_inr(data.get("total", 0))}.'}
        if tool_name == 'preview_order':
            return {'status': 'completed', 'response': sanitize_text(data.get('summary') or 'Order preview ready.')}
        if tool_name == 'track_order':
            return {'status': 'completed', 'response': f'Order {data.get("order_reference", "")} status: {data.get("status", "UNKNOWN")}.'}
        if tool_name == 'list_orders':
            orders = data.get('orders') or []
            if not orders:
                return {'status': 'completed', 'response': 'You have no orders yet.'}
            lines = [
                f'- {o.get("order_reference", o.get("order_id", ""))} ({o.get("status", "UNKNOWN")}) — {_fmt_inr(o.get("total", 0))}'
                for o in orders[:5]
            ]
            return {'status': 'completed', 'response': f'Your recent order(s) ({data.get("total", len(orders))} total):\n' + '\n'.join(lines)}

        return {'status': 'completed', 'response': 'Done.'}

    async def handle_error(state: AgentState) -> dict[str, Any]:
        return {
            'status': 'error',
            'response': sanitize_text(state.get('response') or 'An error occurred while processing your request.'),
        }

    return {
        'receive_message': receive_message,
        'understand_intent': understand_intent,
        'decide_action': decide_action,
        'call_mcp_tool': call_mcp_tool,
        'validate_tool_result': validate_tool_result,
        'check_pending_approval': check_pending_approval,
        'generate_response': generate_response,
        'handle_error': handle_error,
    }
