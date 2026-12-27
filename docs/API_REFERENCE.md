# API Reference

All REST endpoints omit required trailing slashes (matching `TwiggyGenie/urls.py`). Authenticated endpoints accept `Authorization: Bearer <JWT>` (and browser session cookies + CSRF where enabled).

## Authentication & Profile
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Public | Create user + profile, returns `user`, `profile`, `access`, `refresh` |
| `POST` | `/api/auth/login/` | Public | Authenticate credentials, returns `access`, `refresh` |
| `POST` | `/api/auth/token/refresh/` | Public | Exchange refresh JWT for a new access JWT |
| `GET` | `/api/auth/profile/` | Required | Fetch authenticated user's profile |
| `PATCH` | `/api/auth/profile/` | Required | Update diet, allergens, city, default budget, address, coords |
| `POST` | `/api/eval/token` | Public (throttled) | Create fresh isolated eval user; body `{diet, allergens, city, budget}`; returns `201 {"token": "<jwt>"}` |

## Restaurants & Menus
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/restaurants` | Required | Search open restaurants & eligible dishes (`city`, `cuisine`, `query`, `restaurant_name`, `diet`, `exclude_allergens`, `min_rating`, `min_dish_rating`, `max_price`, `max_total`, `order_budget`, `quantity`, `min_spice`, `max_spice`, `max_eta_minutes`, `limit`, `cursor`) |
| `GET` | `/api/restaurants/<restaurant_id>/menu` | Required | Retrieve filtered menu for one restaurant (returns `is_open: false` for closed restaurants) |

Returns optional `search_meta` (`city`, `available_cuisines_in_city`, `exists_at_higher_budget`, `available_in_cities`) when `restaurants` is empty.

## Shopping Cart & Flexible Budget
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/cart` | Required | View active cart, totals, budget summary, ETA, violations |
| `POST` | `/api/cart/items` | Required | Add item `{dish_id, quantity, expected_cart_version?}` |
| `PATCH` | `/api/cart/items/<dish_id>` | Required | Set exact quantity (`0` removes item) |
| `DELETE` | `/api/cart/items/<dish_id>` | Required | Remove item from cart |
| `POST` | `/api/cart/swap` | Required | Atomically swap dish (`old_dish_id`, `new_dish_id`, `quantity?`) |
| `PATCH` | `/api/cart/constraints` | Required | Tighten cart diet / allergen / ETA constraints |
| `PATCH` | `/api/cart/budget` | Required | Set `{"order_budget": 800}` or reset with `{"order_budget": null}` |

## Orders & Live Tracking (SSE)
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/orders/preview` | Required | Validate cart and return `confirmation_id` (or high-value challenge if `> ₹2,000`) |
| `POST` | `/api/orders/high-value-confirmation` | Required | Acknowledge high-value challenge; returns final `confirmation_id` |
| `POST` | `/api/orders/place` | Required | Place order atomically with single-use `confirmation_id` |
| `GET` | `/api/orders` | Required | List authenticated user's orders (`limit`, `offset`) |
| `GET` | `/api/orders/<order_id>` | Required | Order detail (accepts UUID or `order_reference`, e.g. `TG-XXXXXXXX`) |
| `GET` | `/api/orders/<order_id>/track` | Required | Order status & timeline (UUID or `order_reference`) |
| `POST` | `/api/orders/<order_id>/cancel` | Required | Cancel `PLACED` or `ACCEPTED` order (`{reason?}`) |
| `GET` | `/api/orders/stream` | Required (throttled) | Bounded SSE stream of authenticated user's orders (`?once=1`, `?interval=3`, `?max_seconds=25`) |
| `GET` | `/api/orders/<order_id>/stream` | Required (throttled) | Bounded SSE stream for one order; emits `retry: 3000`, `status`, `complete` (`DELIVERED`/`CANCELLED`) |

## AI Agent & Conversations (SSE)
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/agent/chat` | Required (throttled) | Run one LangGraph turn `{message, conversation_id?}` |
| `POST` | `/api/agent/chat/stream` | Required (throttled) | SSE stream emitting `status` → `meta` → `tool*` → `token*` → `done` (or `error`) |
| `POST` | `/api/agent/approve` | Required | Deterministically approve/reject pending mutation `{approval_id, decision}` |
| `GET` | `/api/agent/conversations` | Required | List user's conversations |
| `DELETE` | `/api/agent/conversations` | Required | Delete all of user's conversations |
| `GET` | `/api/agent/conversations/<conversation_id>` | Required | Get conversation messages & `last_context` |
| `DELETE` | `/api/agent/conversations/<conversation_id>` | Required | Delete one conversation |
| `POST` | `/api/agent/conversations/<conversation_id>/clear` | Required | Clear messages, pending approvals, and context for one conversation |

## Web Pages (Session Auth)
- `/` — Home
- `/accounts/signup/`, `/accounts/login/`, `/accounts/logout/` (POST), `/accounts/profile/`, `/accounts/profile/edit/`
- `/restaurants/`, `/restaurants/<restaurant_id>/menu/`
- `/cart/`
- `/orders/`, `/orders/checkout/`, `/orders/<order_id>/`, `/orders/<order_id>/cancel/` (POST)
- `/chat/` — Genie Chat Dashboard
