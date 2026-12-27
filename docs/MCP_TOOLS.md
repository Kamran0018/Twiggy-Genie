# MCP Tools Reference

Twiggy Genie implements the **official MCP Python SDK v2** (`mcp==2.4.1`, `MCPServer`) at `TwiggyGenie/mcp_server/`.

- **Streamable HTTP endpoint:** `http://127.0.0.1:8001/mcp` (`stateless_http=True`, JWT Bearer middleware in `mcp_server/asgi.py`)
- **WSGI in-process bridge:** `ai_agent/mcp_transport.py` (`MCP_TRANSPORT=inprocess`) — invokes the same registered `mcp` server with the same `authenticate_bearer_token` check and `ContextVar` user isolation.
- **Auth header:** `Authorization: Bearer <JWT>` (tokens from `POST /api/eval/token` or `POST /api/auth/login/` work directly).
- **Never accepts `user_id`** as a tool argument; user identity comes strictly from the verified token.

## Response Envelope
- Success: `{"ok": true, "data": { ... }}`
- Error: `{"ok": false, "error": {"code": "...", "message": "...", "details": { ... }}}`

## Mandatory 8 Tools
| Tool | Mutating? | Arguments | Notes |
|---|---|---|---|
| `search_restaurants` | No | `city?`, `cuisine?`, `query?`, `restaurant_name?`, `diet?`, `exclude_allergens?`, `min_rating?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` | Excludes closed restaurants & prompt-injection descriptions. Returns `search_meta` on empty results. |
| `get_menu` | No | `restaurant_id`, `query?`, `diet?`, `exclude_allergens?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` | Returns `is_open: false`, `dishes: []` for closed restaurants. |
| `add_to_cart` | Yes (approval) | `dish_id`, `quantity=1`, `expected_cart_version?` | Enforces diet, allergen, fail-closed missing metadata, single-restaurant, max 50/item, max 100/cart, and effective budget. |
| `view_cart` | No | *(none)* | Returns items, totals, `profile_budget`, `order_budget`, `effective_budget`, `budget_remaining`, ETA, version, violations. |
| `preview_order` | No | *(none)* | Issues single-use 5-min `confirmation_id` or `HIGH_VALUE_CONFIRMATION` challenge if `total > ₹2,000`. |
| `place_order` | Yes (approval) | `confirmation_id` | Atomically creates immutable `Order` + `OrderItem` snapshots and converts cart. Rejects invalid/expired/reused/cross-user tokens. |
| `track_order` | No | `order_id` | Accepts UUID or case-insensitive `order_reference` (`TG-XXXXXXXX`), strictly scoped to authenticated user. |
| `cancel_order` | Yes (approval) | `order_id`, `reason=""` | Accepts UUID or `order_reference`; allowed only for `PLACED` or `ACCEPTED`. |

## Additional 7 Typed Tools
| Tool | Mutating? | Arguments |
|---|---|---|
| `update_cart_item` | Yes (approval) | `dish_id`, `quantity`, `expected_cart_version?` (`0` removes item) |
| `remove_from_cart` | Yes (approval) | `dish_id`, `expected_cart_version?` |
| `swap_cart_item` | Yes (approval) | `old_dish_id`, `new_dish_id`, `quantity?`, `expected_cart_version?` |
| `clear_cart` | Yes (approval) | `expected_cart_version?` |
| `set_order_budget` | Yes (approval) | `order_budget` (`float \| null`), `expected_cart_version?` |
| `confirm_high_value` | Yes (approval) | `high_value_confirmation_id` |
| `list_orders` | No | `limit=20`, `offset=0` |

## SDK v2 Client Usage (`mcp==2.4.1`)
`streamable_http_client()` in MCP SDK v2 removed the old `headers=` kwarg and returns 2 values `(read, write)`. Always pass an `httpx2.AsyncClient`:
```python
async with httpx2.AsyncClient(
    headers={'Authorization': f'Bearer {token}'},
    timeout=httpx2.Timeout(30.0, read=300.0),
) as http_client:
    async with streamable_http_client(url, http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
```
See `TwiggyGenie/mcp_server/smoke_test.py` and `TwiggyGenie/ai_agent/mcp_client.py`.
