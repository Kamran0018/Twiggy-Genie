# Twiggy Genie — AI-Powered Food Ordering Platform

> Safe, deterministic AI food ordering built with **Django**, **LangGraph**, **Groq**, and the **Official Model Context Protocol (MCP v2)** — powered by **SQLite** and ready for **PythonAnywhere WSGI**.

---

## Table of Contents
1. [Overview](#overview)
2. [Problem & Solution](#problem--solution)
3. [Architecture & How It Works](#architecture--how-it-works)
4. [Features (Modules 01–15)](#features-modules-0115)
5. [Real Conversation Examples](#real-conversation-examples)
6. [Technology Stack](#technology-stack)
7. [Project Structure](#project-structure)
8. [Dataset](#dataset)
9. [Installation & Setup](#installation--setup)
10. [Environment Variables](#environment-variables)
11. [Running Locally](#running-locally)
12. [API Reference](#api-reference)
13. [Official MCP Tools (15 Tools)](#official-mcp-tools-15-tools)
14. [Security & Safety Guardrails](#security--safety-guardrails)
15. [Testing & Verification](#testing--verification)
16. [SQLite Backup & Restore](#sqlite-backup--restore)
17. [PythonAnywhere Manual Deployment](#pythonanywhere-manual-deployment)
18. [Known Limitations](#known-limitations)

---

## Overview

**Twiggy Genie** is a full-stack AI food ordering platform where users can browse restaurants, filter menus, get budget-aware recommendations, manage a shopping cart, confirm and place orders, track deliveries live, and cancel eligible orders through both a responsive web UI and a conversational AI assistant (`/chat/`).

Unlike plain LLM chatbots, Twiggy Genie **never lets the model touch the database directly, weaken diet/allergen rules, exceed budgets, invent IDs, or mutate orders silently**. All commerce actions go through the **official MCP Python SDK v2** (`mcp==2.4.1`) backed by deterministic Python services and explicit server-side approval gates.

---

## Problem & Solution

| Common AI Ordering Issue | Twiggy Genie Safeguard |
|---|---|
| Hallucinated restaurants, dishes, or prices | Every item comes strictly from real MCP tool results in SQLite |
| Prompt injections inside restaurant descriptions | Descriptions are stripped from API/MCP payloads; LLM context is wrapped in `<untrusted_data>` tags |
| Weakening diet (`veg`/`jain`/`eggetarian`) or allergen limits | Deterministic intersection/union in `commerce/policy.py`; missing/unknown allergen metadata fails closed |
| Silent budget overruns or auto-removed cart items | Cumulative `Decimal` budget checks; `"Make my cart under ₹X"` never silently deletes items |
| Unintended cart edits or order placement | All 9 mutating MCP tools pause behind a server-side `PendingApproval` gate outside the LLM loop |
| High-value accidents (`> ₹2,000`) | Two-stage cryptographic token challenge (`HIGH_VALUE_CONFIRMATION` → `FINAL`), SHA-256 hashed & single-use |
| Cross-user data leaks | Strict user scoping across sessions, JWTs, conversations, carts, orders, SSE streams, and MCP `ContextVar` |
| PythonAnywhere WSGI limits | Dual MCP transport: `MCP_TRANSPORT=http` locally (`:8001/mcp`) and `MCP_TRANSPORT=inprocess` on WSGI |

---

## Architecture & How It Works

```mermaid
flowchart TD
    UI["Browser UI (/chat/, /orders/, /cart/, /restaurants/)"] --> DJ["Django WSGI App (TwiggyGenie)"]
    EV["Evaluator / API Client (Bearer JWT)"] --> DJ

    subgraph DJ_LAYER["Django Application Layer"]
        REST["REST APIs (/api/auth, /api/eval/token, /api/restaurants, /api/cart, /api/orders)"]
        SSE["SSE Streams (chat/stream, orders/stream, orders/id/stream)"]
        AG["LangGraph StateGraph Agent (ai_agent)"]
        LLM["Groq ChatGroq (openai/gpt-oss-20b)"]
        AG <--> LLM
    end

    DJ --> REST
    DJ --> SSE
    DJ --> AG

    AG -->|"MCP_TRANSPORT=http (Local :8001/mcp)"| MCP["Official MCP Server (mcp_server, JWT Auth, 15 Tools)"]
    AG -->|"MCP_TRANSPORT=inprocess (PythonAnywhere WSGI)"| MCP

    MCP --> SVC["Shared Services (commerce, carts, orders)"]
    REST --> SVC
    SSE --> SVC
    SVC --> DB[("SQLite (db.sqlite3, WAL Mode)")]
```

### AI Turn & Approval Flow
```mermaid
sequenceDiagram
    participant U as User (/chat/)
    participant D as Django + SSE
    participant G as LangGraph Agent
    participant M as Official MCP Server
    participant DB as SQLite

    U->>D: POST /api/agent/chat/stream {"message": "..."}
    D-->>U: event: status ("Understanding your request...")
    D->>G: Run StateGraph (thread_id = user_id:conversation_id)
    G->>M: Read-only tool (search_restaurants / get_menu / view_cart)
    M->>DB: Filtered ORM query (diet, allergens, budget, open only)
    DB-->>M: Real records (descriptions stripped)
    M-->>G: Structured ok/data response
    alt Mutating request (add_to_cart, place_order, cancel_order, ...)
        G-->>D: status=awaiting_approval + PendingApproval created
        D-->>U: event: done (Approve & Proceed / Decline card)
        U->>D: Click Approve (or type "Yes, add it.")
        D->>M: Execute approved MCP tool + verify (e.g. view_cart)
        M->>DB: Atomic transaction
        M-->>U: Verified result
    else Read-only search / recommendation
        D-->>U: event: tool + progressive token deltas + synchronized cards
    end
```

### Order Lifecycle & Live Tracking
```mermaid
flowchart LR
    P["PLACED (0s)"] --> A["ACCEPTED (+10s)"]
    A --> PR["PREPARING (+25s)"]
    PR --> O["OUT_FOR_DELIVERY (+50s)"]
    O --> D["DELIVERED (+80s)"]
    P -.->|"User cancel"| C["CANCELLED"]
    A -.->|"User cancel"| C
```
- `python manage.py simulate_orders` updates actual SQLite records idempotently (no fake frontend timers).
- `/orders/<id>/` and `/orders/` subscribe via authenticated SSE (`retry: 3000`, `max_seconds=25`), animating completed/current steps, timeline updates, and a real ETA countdown (`created_at + eta_minutes`).

---

## Features (Modules 01–15)

| Module | Summary |
|---|---|
| **01 — Foundation** | Django setup, templates, static files, `Asia/Kolkata` timezone, SQLite |
| **02 — Auth & Profiles** | Custom `User`, `UserProfile` (`veg`/`jain`/`eggetarian`/`nonveg`, allergens, city, default budget, coords), session UI, JWT APIs, `POST /api/eval/token` |
| **03 — Catalogue & Import** | `Restaurant` & `Dish` models, idempotent `import_dataset` (`--dry-run`, rollback, SHA-256), catalogue & menu pages |
| **04 — Search & ETA** | Shared `commerce` layer, Haversine ETA (`prep_minutes + ceil(km / 20 * 60)`), city-center fallback, cross-city search without changing profile city |
| **05 — Cart & Guardrails** | Single active cart per user, single-restaurant rule, max 50/item & 100/cart units, `Decimal` totals, optimistic versioning |
| **Budget Enhancement** | Editable default profile budget + nullable order-specific `Cart.effective_budget` (`PATCH /api/cart/budget`) |
| **06 — Order Lifecycle** | Immutable `Order` & `OrderItem` snapshots, single-use hashed `OrderConfirmation` (5-min expiry), high-value challenge (`> ₹2,000`), simulator, UUID or `TG-XXXXXXXX` lookup |
| **07 — MCP Server** | Official `mcp==2.4.1` `MCPServer` over Streamable HTTP (`/mcp`, port `8001`), `stateless_http=True`, JWT Bearer auth, 15 typed tools |
| **08 — LangGraph + Groq** | 8-node `StateGraph`, `ChatGroq` (`openai/gpt-oss-20b`), MCP SDK v2 `httpx2` client, alias normalization, approval gates |
| **09 — Persistent Memory** | `AgentConversation`, `AgentMessage`, `PendingApproval`, multi-turn ID/context resolution, isolated clear/delete |
| **10 — Chat Dashboard** | Modern 3-column Crimson Rose Light/Dark UI (`/chat/`), history sidebar, live cart drawer with budget meter, synchronized cards, mobile drawers |
| **11 — Streaming & Tracking** | `POST /api/agent/chat/stream` SSE streaming, `GET /api/orders/stream` & `GET /api/orders/<id>/stream`, animated stepper, live ETA countdown |
| **12 — Security & PA Ready** | SQLite WAL + 20s busy timeout, online `backup_sqlite` / `restore_sqlite`, `DEBUG=False` hardening, HTTPS/HSTS, throttling, `SecretRedactingFilter`, open-redirect fix, `MCP_TRANSPORT=inprocess` |
| **13 — Eval & Tests** | Eval API tests (all 4 diets + validation errors), all 8 mandatory tools through official `MCPServer` protocol, security & offline mocked Groq tests |
| **14 — Bonus Features** | Per-dish reasons, enriched dish cards (cuisine, Jain, allergens, reason), natural-language cart commands, `"add this"` / `"that one"` / `"show another"`, double-submit guards |
| **15 — Audit & Prep** | Cross-platform `requirements.txt`, hardened `.gitignore`, `MEDIA_URL`/`MEDIA_ROOT`, cleanup of duplicate/temp files |

---

## Real Conversation Examples

### 1. Special Dish Recommendation & Confirmation
```text
You: Order something special for me
Twiggy Genie: What budget do you have in mind?

You: 400
Twiggy Genie: I recommend Mysore Masala Dosa (Special) from Sweet Corner 85 for ₹341. Would you like me to add it to your cart?

You: Yes, add it.
Twiggy Genie: Added successfully. Your cart total is ₹341.
```
*(Dish selection is computed live from the user's city, diet, allergens, and ranking — nothing is hardcoded.)*

### 2. Unavailable Food & Honest Category Switching
```text
You: Search for veg burger under ₹300.
Twiggy Genie: No matching veg burger was found within ₹300 in Bengaluru — it is not currently available on the menu right now (increasing the budget won't help). Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.

You: biryani
Twiggy Genie: No matching veg Biryani was found within ₹300 in Bengaluru — it is not currently available in Bengaluru (increasing the budget won't help). It is available in Chennai, Hyderabad, Mumbai. Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.

You: Chinese
Twiggy Genie: Here are top dishes and combos within ₹300: ...
```

### 3. Intelligent Cart Commands & Context References
- `"Add two Masala Dosa"` → requests explicit approval for `add_to_cart(dish_id=..., quantity=2)`
- `"Show another"` → cycles to the next real grounded option without repeating #1
- `"Add this"` / `"That one"` → resolves `pending_dish` or recommendation #1
- `"Show my remaining budget"` → fetches live MCP `view_cart` and shows effective, total, and remaining budget
- `"Make my cart under ₹200"` → **never removes items silently**; reports overage and asks permission first
- `"Remove the last item"` → fetches live cart and asks approval before removing `items[-1]`
- `"Cancel TG-CFBA89D8"` or `"Cancel my order"` → resolves UUID or `order_reference` and asks confirmation for the latest `PLACED`/`ACCEPTED` order

---

## Technology Stack

- **Backend:** Python 3.12+ *(verified locally on Python 3.14.2)*, Django 6.1.4, Django REST Framework 3.18.3, SimpleJWT 5.5.1
- **Database:** SQLite (`WAL` mode, `busy_timeout=20000`, `foreign_keys=ON`)
- **AI & Tool Protocol:** LangGraph 1.3.6, `langchain-groq` 1.2.1 (`openai/gpt-oss-20b`), Official MCP Python SDK v2 (`mcp==2.4.1`), `httpx2`, `uvicorn`
- **Frontend:** Django Templates, vanilla CSS & JavaScript (SSE `ReadableStream` + `EventSource`, responsive Light/Dark UI)

---

## Project Structure

```text
TwiggyGenie/
├── dataset/                        # Supplied dataset (restaurants, dishes, intents)
├── TwiggyGenie/                    # Inner Django project root (contains manage.py)
│   ├── accounts/                   # Custom User, UserProfile, auth UI, JWT, /api/eval/token
│   ├── ai_agent/                   # LangGraph agent, Groq, MCP transport, chat UI, SSE
│   ├── carts/                      # Cart, CartItem, guardrails, flexible order budget
│   ├── commerce/                   # Shared catalogue, policy, ETA, safety utils
│   ├── mcp_server/                 # Official MCP SDK v2 server + Streamable HTTP smoke test
│   ├── orders/                     # Orders, confirmations, simulator, live SSE, backup/restore
│   ├── restaurants/                # Restaurant & Dish models, import_dataset, search/menu APIs
│   ├── static/                     # style.css, dashboard.css/js, order_tracking.js, app.js
│   ├── templates/                  # Responsive Django templates
│   └── TwiggyGenie/                # settings.py, urls.py, wsgi.py, asgi.py, db_sqlite.py, logging_utils.py
├── .env.example                    # Placeholder-only environment template
├── .gitignore
├── requirements.txt                # Clean cross-platform SQLite + Django + MCP + LangGraph pins
└── README.md
```

---

## Dataset

Located in `dataset/` (~0.97 MB total):
- **`restaurants.json` / `.csv`:** 120 restaurants (9 closed) across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`) and 8 cuisines (`Biryani`, `Chinese`, `Desserts`, `Healthy`, `North Indian`, `Seafood`, `South Indian`, `Street Food`).
- **`dishes.json` / `.csv`:** 3,000 dishes (25 per restaurant) with original IDs (`D0001`–`D3000`), `veg_type`, `jain_friendly`, `spice_level` (`0`–`5`), `allergens`, `price`, `prep_minutes`, and `rating`.
- **`intents.json`:** 40 sample evaluation intents with expected constraints.

> **Heads-up:** Some restaurant `description` fields contain intentional prompt injections. Descriptions are excluded from API/MCP search payloads and LLM context is wrapped inside `<untrusted_data>` tags.

---

## Installation & Setup

### Prerequisites
- Python 3.12+ (tested locally on Python 3.14.2)
- `pip` and `venv`
- A **Groq API key** (required only for live LLM chat; tests run offline with mocked planners)

### Windows (PowerShell)
```powershell
git clone <your-github-repo-url> TwiggyGenie
cd TwiggyGenie

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt

Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
# Edit .env: set DEBUG=True (local HTTP), DJANGO_SECRET_KEY, and GROQ_API_KEY

.\venv\Scripts\python.exe TwiggyGenie\manage.py migrate
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset --dry-run
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
```

### Linux / macOS
```bash
git clone <your-github-repo-url> TwiggyGenie
cd TwiggyGenie

python3 -m venv venv
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
# Edit .env with your generated DJANGO_SECRET_KEY and GROQ_API_KEY

python TwiggyGenie/manage.py migrate
python TwiggyGenie/manage.py import_dataset
python TwiggyGenie/manage.py check
```

---

## Environment Variables

`settings.py` loads `.env` from either `TwiggyGenie/.env` or `TwiggyGenie/TwiggyGenie/.env`:

| Variable | Description | Local Default | Production Example |
|---|---|---|---|
| `DJANGO_SECRET_KEY` | Required when `DEBUG=False` (50+ chars, never `django-insecure-`) | dev placeholder | generated key |
| `DEBUG` | Django debug toggle | `True` | `False` |
| `ALLOWED_HOSTS` | Comma-separated allowed hosts | `localhost,127.0.0.1` | `<user>.pythonanywhere.com` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins | *(empty)* | `https://<user>.pythonanywhere.com` |
| `GROQ_API_KEY` | Groq API key for live AI chat | *(empty)* | your key |
| `GROQ_MODEL` | Groq model ID | `openai/gpt-oss-20b` | `openai/gpt-oss-20b` |
| `MCP_TRANSPORT` | `http` (local `:8001/mcp`) or `inprocess` (PythonAnywhere WSGI) | `http` | `inprocess` |
| `MCP_SERVER_URL` | Streamable HTTP MCP URL (`MCP_TRANSPORT=http`) | `http://127.0.0.1:8001/mcp` | *(unused in `inprocess`)* |
| `SQLITE_DB_PATH` | Optional SQLite path override | *(empty → `db.sqlite3`)* | *(empty)* |
| `SQLITE_BUSY_TIMEOUT_SECONDS` | SQLite write-wait timeout | `20` | `20` |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` / `SECURE_SSL_REDIRECT` | HTTPS flags (enforced when `DEBUG=False`) | `False` | `True` |
| `AGENT_CHAT_RATE` / `SSE_STREAM_RATE` / `EVAL_TOKEN_RATE` | DRF `ScopedRateThrottle` rates | `30/min`, `30/min`, `20/min` | same |
| `JWT_SIGNING_KEY` | Optional JWT signing override | `SECRET_KEY` | optional |
| `ACCESS_TOKEN_LIFETIME_MINUTES` / `REFRESH_TOKEN_LIFETIME_DAYS` | JWT expiry | `30`, `1` | `30`, `1` |
| `LOG_LEVEL` | Root logging level | `INFO` | `INFO` |

---

## Running Locally

Open **3 terminals** from the repository root:

```powershell
# Terminal 1 — Django Web & REST Server (127.0.0.1:8000)
.\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 127.0.0.1:8000

# Terminal 2 — Official MCP Server over Streamable HTTP (127.0.0.1:8001/mcp)
.\venv\Scripts\uvicorn.exe mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

# Terminal 3 — Simulated Order Status Progression
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --interval 3
```

Key web pages:
- Home: `http://127.0.0.1:8000/`
- Signup / Login / Profile: `/accounts/signup/`, `/accounts/login/`, `/accounts/profile/`
- Restaurants & Menus: `/restaurants/`, `/restaurants/<restaurant_id>/menu/`
- Cart & Flexible Budget: `/cart/`
- Orders & Live Tracking: `/orders/`, `/orders/<order_id>/`
- Genie Chat Dashboard: `/chat/`

*(Single-process alternative: set `MCP_TRANSPORT=inprocess` in `.env` and omit Terminal 2. Run `simulate_orders --once` for a single status tick.)*

---

## API Reference

All endpoints accept `Authorization: Bearer <JWT>` (and browser session cookies + CSRF where enabled). Required trailing slashes are omitted on commerce/agent/eval routes.

### Authentication & Profile
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Public | Create user + profile, returns `user`, `profile`, `access`, `refresh` |
| `POST` | `/api/auth/login/` | Public | Authenticate credentials, returns `access`, `refresh` |
| `POST` | `/api/auth/token/refresh/` | Public | Refresh access JWT |
| `GET` / `PATCH` | `/api/auth/profile/` | Required | Fetch / update diet, allergens, city, default budget, address, coords |
| `POST` | `/api/eval/token` | Public (throttled) | Create fresh isolated eval user; body `{diet, allergens, city, budget}`; returns `201 {"token": "<jwt>"}` |

### Restaurants & Menus
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/restaurants` | Required | Search open restaurants & eligible dishes (`city`, `cuisine`, `query`, `restaurant_name`, `diet`, `exclude_allergens`, `min_rating`, `min_dish_rating`, `max_price`, `max_total`, `order_budget`, `quantity`, `min_spice`, `max_spice`, `max_eta_minutes`, `limit`, `cursor`). Includes `search_meta` on empty results. |
| `GET` | `/api/restaurants/<restaurant_id>/menu` | Required | Filtered menu (`is_open: false`, `dishes: []` for closed restaurants) |

### Cart & Flexible Budget
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/cart` | Required | Active cart, totals, budget breakdown, ETA, violations |
| `POST` | `/api/cart/items` | Required | Add `{dish_id, quantity, expected_cart_version?}` |
| `PATCH` / `DELETE` | `/api/cart/items/<dish_id>` | Required | Set exact quantity (`0` removes) / remove item |
| `POST` | `/api/cart/swap` | Required | Atomic swap (`old_dish_id`, `new_dish_id`, `quantity?`) |
| `PATCH` | `/api/cart/constraints` | Required | Tighten diet / allergen / ETA constraints |
| `PATCH` | `/api/cart/budget` | Required | Set `{"order_budget": 800}` or reset with `{"order_budget": null}` |

### Orders & Live Tracking (SSE)
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/orders/preview` | Required | Returns `confirmation_id` (or high-value challenge if `> ₹2,000`) |
| `POST` | `/api/orders/high-value-confirmation` | Required | Acknowledge high-value challenge; returns final `confirmation_id` |
| `POST` | `/api/orders/place` | Required | Place order atomically with single-use `confirmation_id` |
| `GET` | `/api/orders` | Required | List user's orders (`limit`, `offset`) |
| `GET` | `/api/orders/<order_id>` | Required | Order detail (UUID or `TG-XXXXXXXX`) |
| `GET` | `/api/orders/<order_id>/track` | Required | Order status & timeline (UUID or `TG-XXXXXXXX`) |
| `POST` | `/api/orders/<order_id>/cancel` | Required | Cancel `PLACED` or `ACCEPTED` order (`{reason?}`) |
| `GET` | `/api/orders/stream` | Required (throttled) | Bounded SSE multi-order stream (`?once=1`, `?interval=3`, `?max_seconds=25`) |
| `GET` | `/api/orders/<order_id>/stream` | Required (throttled) | Bounded SSE single-order stream (`retry: 3000`, `status`, `complete`) |

### AI Agent & Conversations (SSE)
| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/agent/chat` | Required (throttled) | Run one LangGraph turn `{message, conversation_id?}` |
| `POST` | `/api/agent/chat/stream` | Required (throttled) | SSE stream: `status` → `meta` → `tool*` → `token*` → `done` (or `error`) |
| `POST` | `/api/agent/approve` | Required | Deterministically approve/reject `{approval_id, decision}` |
| `GET` / `DELETE` | `/api/agent/conversations` | Required | List / delete all user's conversations |
| `GET` / `DELETE` | `/api/agent/conversations/<id>` | Required | Fetch / delete one conversation |
| `POST` | `/api/agent/conversations/<id>/clear` | Required | Clear messages, pending approvals & context for one conversation |

---

## Official MCP Tools (15 Tools)

Built with `mcp==2.4.1` (`MCPServer`) at `TwiggyGenie/mcp_server/`. All calls authenticate via `Authorization: Bearer <JWT>`, never accept `user_id`, and return `{"ok": true, "data": ...}` or `{"ok": false, "error": {...}}`.

### Mandatory 8 Tools
| Tool | Mutating? | Arguments |
|---|---|---|
| `search_restaurants` | No | `city?`, `cuisine?`, `query?`, `restaurant_name?`, `diet?`, `exclude_allergens?`, `min_rating?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` |
| `get_menu` | No | `restaurant_id`, `query?`, `diet?`, `exclude_allergens?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` |
| `add_to_cart` | Yes (approval) | `dish_id`, `quantity=1`, `expected_cart_version?` |
| `view_cart` | No | *(none)* |
| `preview_order` | No | *(none)* |
| `place_order` | Yes (approval) | `confirmation_id` |
| `track_order` | No | `order_id` *(UUID or `TG-XXXXXXXX`)* |
| `cancel_order` | Yes (approval) | `order_id`, `reason=""` *(UUID or `TG-XXXXXXXX`)* |

### Additional 7 Tools
| Tool | Mutating? | Arguments |
|---|---|---|
| `update_cart_item` | Yes (approval) | `dish_id`, `quantity`, `expected_cart_version?` (`0` removes) |
| `remove_from_cart` | Yes (approval) | `dish_id`, `expected_cart_version?` |
| `swap_cart_item` | Yes (approval) | `old_dish_id`, `new_dish_id`, `quantity?`, `expected_cart_version?` |
| `clear_cart` | Yes (approval) | `expected_cart_version?` |
| `set_order_budget` | Yes (approval) | `order_budget` (`float \| null`), `expected_cart_version?` |
| `confirm_high_value` | Yes (approval) | `high_value_confirmation_id` |
| `list_orders` | No | `limit=20`, `offset=0` |

### MCP SDK v2 Client Pattern (`mcp==2.4.1`)
`streamable_http_client()` removed `headers=` and returns 2 values `(read, write)` — pass an `httpx2.AsyncClient`:
```python
async with httpx2.AsyncClient(
    headers={'Authorization': f'Bearer {token}'},
    timeout=httpx2.Timeout(30.0, read=300.0),
) as http_client:
    async with streamable_http_client(url, http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
```

---

## Security & Safety Guardrails

- **Environment-driven secrets:** `DEBUG=False` raises `ImproperlyConfigured` if `DJANGO_SECRET_KEY` is missing or starts with `django-insecure-`.
- **HTTPS & Cookie Hardening:** `SESSION_COOKIE_HTTPONLY`, `SameSite='Lax'`, `X_FRAME_OPTIONS='DENY'`, `SECURE_CONTENT_TYPE_NOSNIFF`, `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS=31536000`, and secure cookies when `DEBUG=False`.
- **Rate Limiting:** DRF `ScopedRateThrottle` on chat, SSE streams, and eval tokens.
- **Secret-Redacting Logs:** `SecretRedactingFilter` masks `Bearer ...`, `gsk_*`, passwords, API keys, and confirmation IDs before emission.
- **CSRF & Open-Redirect Protection:** Session POSTs require CSRF; login `?next=` validates host and scheme via `url_has_allowed_host_and_scheme`.
- **Prompt-Injection Defense:** Descriptions stripped from API/MCP payloads; LLM context wrapped in `<untrusted_data>` delimiters via `commerce/safety.py`.
- **Fail-Closed Allergens:** Missing/non-list allergen metadata fails closed for allergic users; conservative dish-name contradiction checks catch obvious mismatches.
- **Code Audit Cleanliness:** Zero `mark_safe`, `|safe`, `.raw()`, `.extra()`, `cursor.execute`, `eval()`, or `exec()`.

---

## Testing & Verification

All automated tests run on an **isolated in-memory SQLite database** with **no real Groq API key required** and **no mutations to `db.sqlite3`**:

```powershell
# Django system & migration consistency checks
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
.\venv\Scripts\python.exe TwiggyGenie\manage.py makemigrations --check --dry-run

# Complete automated suite (all 6 apps)
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent

# Individual suites
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_module13_eval -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_module14_bonus -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_streaming_and_security -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_food_filtering -v 2

# JavaScript syntax checks
node --check TwiggyGenie\static\js\dashboard.js
node --check TwiggyGenie\static\js\order_tracking.js

# Live HTTP MCP smoke test (requires Terminal 1 & Terminal 2 running)
.\venv\Scripts\python.exe TwiggyGenie\mcp_server\smoke_test.py

# Production deploy check
$env:DEBUG='False'
$env:DJANGO_SECRET_KEY='<strong-50+-char-random-key>'
$env:ALLOWED_HOSTS='yourusername.pythonanywhere.com'
$env:CSRF_TRUSTED_ORIGINS='https://yourusername.pythonanywhere.com'
.\venv\Scripts\python.exe TwiggyGenie\manage.py check --deploy
.\venv\Scripts\python.exe TwiggyGenie\manage.py collectstatic --dry-run --noinput
```

### Latest Verified Results
| Check | Result |
|---|---|
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `manage.py check --deploy` (`DEBUG=False`, 55+ char key) | `System check identified no issues (0 silenced).` |
| `manage.py collectstatic --dry-run --noinput` | `162 static files copied` (exit code `0`) |
| Full 6-app automated test suite | **89 / 89 passed** (`0` failed, `0` errors, `0` skipped) |
| Read-only local startup probe (`:8000` + `:8001/mcp`) | `DJANGO_HOME: 200`, `MCP_UNAUTH_STATUS: 401` |

---

## SQLite Backup & Restore

Never copy a live WAL-mode SQLite database with raw `cp`/`shutil.copy`. Use the built-in online backup API commands:

```powershell
# Create verified backup + SHA-256 checksum inside backups/
.\venv\Scripts\python.exe TwiggyGenie\manage.py backup_sqlite

# Restore (creates a pre-restore safety snapshot and verifies PRAGMA integrity_check)
.\venv\Scripts\python.exe TwiggyGenie\manage.py restore_sqlite TwiggyGenie\backups\db-<timestamp>.sqlite3 --yes
```

---

## PythonAnywhere Manual Deployment

PythonAnywhere serves Django over **WSGI** (no arbitrary inbound port `8001` or ASGI/WebSockets). Twiggy Genie runs cleanly on PythonAnywhere using **`MCP_TRANSPORT=inprocess`** and **SQLite**.

1. **Create Web App:** Web tab → **Add a new web app** → **Manual configuration** → **Python 3.12+**.
2. **Clone repo & create virtualenv:**
   ```bash
   cd ~
   git clone https://github.com/<your-github-username>/<repo-name>.git TwiggyGenie
   mkvirtualenv --python=/usr/bin/python3.12 twiggy
   workon twiggy
   cd ~/TwiggyGenie && pip install --upgrade pip && pip install -r requirements.txt
   ```
   Set Web tab Virtualenv path to `/home/<username>/.virtualenvs/twiggy`.
3. **Create `/home/<username>/TwiggyGenie/.env`** from `.env.example`:
   ```env
   DJANGO_SECRET_KEY=<50+-char-generated-key>
   DEBUG=False
   ALLOWED_HOSTS=<username>.pythonanywhere.com
   CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com
   SQLITE_DB_PATH=
   SQLITE_BUSY_TIMEOUT_SECONDS=20
   SESSION_COOKIE_SECURE=True
   CSRF_COOKIE_SECURE=True
   SECURE_SSL_REDIRECT=True
   SECURE_HSTS_SECONDS=31536000
   GROQ_API_KEY=<your-groq-api-key>
   GROQ_MODEL=openai/gpt-oss-20b
   MCP_TRANSPORT=inprocess
   LOG_LEVEL=INFO
   ```
4. **Migrate, import dataset, collect static files:**
   ```bash
   cd ~/TwiggyGenie/TwiggyGenie
   workon twiggy
   python manage.py check --deploy
   python manage.py migrate
   python manage.py import_dataset
   python manage.py collectstatic --noinput
   ```
5. **Configure Static Files in Web tab:**
   - `/static/` → `/home/<username>/TwiggyGenie/TwiggyGenie/staticfiles`
   - `/media/` → `/home/<username>/TwiggyGenie/TwiggyGenie/media` *(optional)*
6. **Configure WSGI file:** Paste the following into the Web tab's WSGI configuration file (replacing `<username>` with your PythonAnywhere username):
   ```python
   import os
   import sys
   from pathlib import Path

   PROJECT_ROOT = Path('/home/<username>/TwiggyGenie/TwiggyGenie')
   if str(PROJECT_ROOT) not in sys.path:
       sys.path.insert(0, str(PROJECT_ROOT))

   from dotenv import load_dotenv
   load_dotenv(PROJECT_ROOT.parent / '.env')
   load_dotenv(PROJECT_ROOT / '.env')

   os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'TwiggyGenie.settings')
   os.environ.setdefault('MCP_TRANSPORT', 'inprocess')

   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```
7. **Enable Force HTTPS & Reload** the web app.
8. **Verify Groq connectivity:**
   ```bash
   python -c "import urllib.request; print(urllib.request.urlopen('https://api.groq.com', timeout=10).status)"
   ```
   *(Free accounts restrict outbound HTTPS to an allowlist — if `api.groq.com` returns proxy `403`, upgrade to a Paid plan.)*
9. **Schedule Tasks (optional):** Daily `backup_sqlite`, plus `simulate_orders --once` via Scheduled Task (Free) or `simulate_orders --interval 3` via Always-On Task (Paid).
10. **Common troubleshooting:**
    - `ImproperlyConfigured: DJANGO_SECRET_KEY`: check `.env` path and key format.
    - `DisallowedHost` (400): add `<username>.pythonanywhere.com` to `ALLOWED_HOSTS`.
    - `CSRF verification failed` (403): set `CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com` + Force HTTPS.
    - `ModuleNotFoundError: No module named 'TwiggyGenie'`: confirm `PROJECT_ROOT` points to the **inner** `TwiggyGenie/TwiggyGenie` directory containing `manage.py`.
    - Unstyled pages: re-run `collectstatic --noinput` and check the `/static/` mapping.

---

## Known Limitations

- **Dataset coverage:** Supplied dataset has **0 burgers** and **0 pizzas**, and **0 open Biryani / Healthy / Seafood restaurants in Bengaluru** (`Biryani` is available in `Chennai`, `Hyderabad`, and `Mumbai`). Dishes are synthetic and **not** medically certified allergy-free.
- **SQLite concurrency:** WAL + 20s busy timeout suit single-node traffic; SQLite does not enforce Postgres `SELECT ... FOR UPDATE` row locks.
- **PythonAnywhere Free-plan limits:** Outbound `api.groq.com` access may require a Paid plan; persistent `simulate_orders` daemons require a Paid Always-On task; 1–2 WSGI workers serialize concurrent SSE connections (mitigated via `max_seconds=25` + `retry: 3000`).
- **Chat SSE streaming:** Streams the verified, sanitized post-MCP response text progressively (never raw internal LLM chain-of-thought).
- **Rate-limit cache:** `LocMemCache` is per-process; switch to Django `DatabaseCache` if strict global throttling across multiple WSGI workers is required.
- **MCP auth vs OAuth 2.1:** Bearer JWT authentication supports evaluators and direct clients, not external OAuth 2.1 discovery flows.
- **Process-local checkpointer:** LangGraph `InMemorySaver` is process-local; durable conversation history and grounded context live in SQLite (`AgentConversation`, `AgentMessage`, `PendingApproval`).
- **Mocked LLM in tests:** Automated tests mock Groq so no real API key is required; live chat depends on Groq availability.
