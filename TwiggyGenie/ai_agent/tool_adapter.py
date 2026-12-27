"""Tool validation, approval classification, and synonym normalization."""

import re
from typing import Any

from accounts.constants import ALLERGEN_ALIASES

# Tools that are read-only and may execute automatically without user approval.
READ_ONLY_TOOLS = {
    'search_restaurants',
    'get_menu',
    'view_cart',
    'preview_order',
    'track_order',
    'list_orders',
}

# Tools that mutate state and ALWAYS require explicit deterministic user approval.
APPROVAL_REQUIRED_TOOLS = {
    'add_to_cart',
    'update_cart_item',
    'remove_from_cart',
    'swap_cart_item',
    'clear_cart',
    'set_order_budget',
    'confirm_high_value',
    'place_order',
    'cancel_order',
}

DIET_AS_CUISINE_ALIASES = {
    'veg': 'veg',
    'vegetarian': 'veg',
    'jain': 'jain',
    'eggetarian': 'eggetarian',
    'nonveg': 'nonveg',
    'non-veg': 'nonveg',
    'non veg': 'nonveg',
}

_FORBIDDEN_LLM_ARGS = {'user_id', 'user', 'token', 'authorization', 'password'}
_NUMBER_RE = re.compile(r'-?\d+(?:\.\d{1,2})?')


def requires_approval(tool_name: str) -> bool:
    return tool_name in APPROVAL_REQUIRED_TOOLS


def normalize_tool_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    """Normalize known allergen, city, diet, ID, and numeric aliases before calling MCP."""
    cleaned = {
        k: v
        for k, v in (arguments or {}).items()
        if str(k).strip().lower() not in _FORBIDDEN_LLM_ARGS
    }

    # Map location -> city when LLM uses 'location' instead of 'city'.
    if 'location' in cleaned and 'city' not in cleaned:
        cleaned['city'] = cleaned.pop('location')
    elif 'location' in cleaned:
        cleaned.pop('location', None)

    # Map order_ref / order_reference -> order_id.
    for alias in ('order_ref', 'order_reference'):
        if alias in cleaned and not cleaned.get('order_id'):
            cleaned['order_id'] = cleaned.pop(alias)
        elif alias in cleaned:
            cleaned.pop(alias, None)

    # Map qty -> quantity and coerce numeric strings cleanly.
    if 'qty' in cleaned and 'quantity' not in cleaned:
        cleaned['quantity'] = cleaned.pop('qty')
    elif 'qty' in cleaned:
        cleaned.pop('qty', None)
    if 'quantity' in cleaned and isinstance(cleaned['quantity'], str):
        m = _NUMBER_RE.search(cleaned['quantity'])
        if m:
            try:
                cleaned['quantity'] = int(float(m.group(0)))
            except ValueError:
                pass

    # Coerce string prices/budgets (e.g. "₹400") to floats.
    for num_key in ('max_price', 'max_total', 'order_budget', 'min_rating', 'min_dish_rating'):
        val = cleaned.get(num_key)
        if isinstance(val, str):
            m = _NUMBER_RE.search(val.replace(',', ''))
            if m:
                try:
                    cleaned[num_key] = float(m.group(0))
                except ValueError:
                    pass

    # Map diet words accidentally placed in 'cuisine' (e.g. cuisine='veg' -> diet='veg').
    cuisine = cleaned.get('cuisine')
    if isinstance(cuisine, str):
        c_key = cuisine.strip().lower()
        if c_key in DIET_AS_CUISINE_ALIASES:
            cleaned.setdefault('diet', DIET_AS_CUISINE_ALIASES[c_key])
            cleaned.pop('cuisine', None)

    if 'exclude_allergens' in cleaned:
        raw_allergens = cleaned['exclude_allergens']
        if isinstance(raw_allergens, str):
            raw_allergens = [raw_allergens]
        if isinstance(raw_allergens, list):
            norm = []
            for item in raw_allergens:
                if isinstance(item, str):
                    key = item.strip().lower().replace('-', '_')
                    norm.append(ALLERGEN_ALIASES.get(key, key))
            cleaned['exclude_allergens'] = norm
    return cleaned


def validate_tool_name(tool_name: str, discovered_tools: list[str]) -> bool:
    if not tool_name:
        return False
    if discovered_tools and tool_name not in discovered_tools:
        return False
    return tool_name in (READ_ONLY_TOOLS | APPROVAL_REQUIRED_TOOLS)


def redact_args(arguments: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive tokens from trace arguments."""
    hidden = {'confirmation_id', 'high_value_confirmation_id', 'token', 'authorization', 'password'}
    return {
        k: ('***' if k.lower() in hidden else v)
        for k, v in (arguments or {}).items()
    }
