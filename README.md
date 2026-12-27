# Twiggy Genie — AI-Powered Food Ordering Platform

> **Safe, deterministic food ordering powered by Django, LangGraph, Groq, and the Official Model Context Protocol (MCP) — backed by SQLite and ready for PythonAnywhere WSGI.**

---

## Table of Contents
1. [Project Overview](#project-overview)
2. [Problem Statement & Solution](#problem-statement--solution)
3. [How Everything Works (Architecture & Flows)](#how-everything-works-architecture--flows)
4. [Complete Feature Walkthrough (Modules 01–15)](#complete-feature-walkthrough-modules-0115)
5. [Real Working Conversation Examples](#real-working-conversation-examples)
6. [Technology Stack](#technology-stack)
7. [Project Structure](#project-structure)
8. [Dataset Overview](#dataset-overview)
9. [Installation & Local Setup](#installation--local-setup)
10. [Environment Variables](#environment-variables)
11. [Running Locally](#running-locally)
12. [API Endpoints Summary](#api-endpoints-summary)
13. [Official MCP Tools (15 Tools)](#official-mcp-tools-15-tools)
14. [Security & Safety Guardrails](#security--safety-guardrails)
15. [Testing & Verification Results](#testing--verification-results)
16. [PythonAnywhere Manual Deployment](#pythonanywhere-manual-deployment)
17. [Documentation Index](#documentation-index)
18. [Known Limitations](#known-limitations)

---

## Project Overview

**Twiggy Genie** is a full-stack AI food ordering platform where users can browse restaurants, search dishes, get personalized budget-aware recommendations, manage a shopping cart, confirm and place orders, track deliveries live, and cancel eligible orders — both through a responsive web UI **and** through a conversational AI assistant (`/chat/`).

Unlike naive LLM chatbots, Twiggy Genie **never lets the language model directly touch the database, weaken dietary/allergen rules, bypass budgets, invent menu IDs, or place orders silently**. Every commerce action executes through the **official MCP Python SDK v2** (`mcp==2.4.1`) backed by deterministic Django/Python services and explicit server-side approval gates.

---

## Problem Statement & Solution

| Common AI Ordering Failure | How Twiggy Genie Prevents It |
|---|---|
| Hallucinated restaurants, dishes, or prices | Every dish/restaurant shown comes strictly from real MCP tool results backed by SQLite |
| Prompt injections hidden in restaurant descriptions | Raw descriptions are stripped from API/MCP payloads; LLM context is wrapped inside `<untrusted_data>` tags |
| Weakening diet (`veg`/`jain`/`eggetarian`) or allergen limits | Deterministic policy intersection/union in `commerce/policy.py`; missing/unknown allergen metadata fails closed |
| Silent budget overruns or auto-removed cart items | Cumulative `Decimal` budget checks; explicit `"Make my cart under ₹X"` never silently deletes items |
| Unintended cart edits or accidental order placement | All 9 mutating MCP tools pause behind a server-side `PendingApproval` gate outside the LLM loop |
| High-value order accidents (`> ₹2,000`) | Two-stage cryptographic token challenge (`HIGH_VALUE_CONFIRMATION` → `FINAL`), hashed & single-use |
| Cross-user data leaks | Strict per-user scoping on sessions, JWTs, conversations, carts, orders, SSE streams, and MCP `ContextVar` |
| PythonAnywhere WSGI incompatibility | Dual MCP transport: `MCP_TRANSPORT=http` locally (`:8001/mcp`) and `MCP_TRANSPORT=inprocess` on WSGI |

---

## How Everything Works (Architecture & Flows)

### System Architecture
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
    G->>M: Read-only tool (e.g. search_restaurants / get_menu / view_cart)
    M->>DB: Filtered ORM query (diet, allergens, budget, open only)
    DB-->>M: Real records (descriptions stripped)
    M-->>G: Structured ok/data response
    alt Mutating request (add_to_cart, place_order, cancel_order, ...)
        G-->>D: status=awaiting_approval + PendingApproval created
        D-->>U: event: done (shows Approve & Proceed / Decline card)
        U->>D: Click Approve (or reply "Yes, add it.")
        D->>M: Execute approved MCP tool + verify (e.g. view_cart)
        M->>DB: Atomic transaction
        M-->>U: Verified result
    else Read-only search / recommendation
        D-->>U: event: tool + progressive token deltas + synchronized cards
    end
```

### Order Lifecycle & Live Tracking Flow
```mermaid
flowchart LR
    P["PLACED (0s)"] --> A["ACCEPTED (+10s)"]
    A --> PR["PREPARING (+25s)"]
    PR --> O["OUT_FOR_DELIVERY (+50s)"]
    O --> D["DELIVERED (+80s)"]
    P -.->|"User cancel"| C["CANCELLED"]
    A -.->|"User cancel"| C
```
- Transitions are applied idempotently to SQLite by `python manage.py simulate_orders` (never faked with frontend timers).
- `/orders/<id>/` and `/orders/` subscribe via authenticated SSE (`retry: 3000`, bounded `max_seconds=25` for WSGI worker safety) and animate the stepper, status timeline, and live ETA countdown automatically.

---

## Complete Feature Walkthrough (Modules 01–15)

| Module | What It Implements |
|---|---|
| **01 — Foundation** | Django project setup, templates, static files, `Asia/Kolkata` timezone, SQLite configuration |
| **02 — Auth & Profiles** | Custom `User` model, `UserProfile` (`veg`/`jain`/`eggetarian`/`nonveg`, allergens, city, default budget, coordinates), session auth UI, JWT REST APIs, mandatory `POST /api/eval/token` |
| **03 — Catalogue & Import** | `Restaurant` & `Dish` models, idempotent `import_dataset` command with dry-run, rollback, and SHA-256 checksums, responsive catalogue & menu pages |
| **04 — Search & ETA** | Shared `commerce` service layer, Haversine ETA (`prep_minutes + ceil(km / 20 * 60)`), deterministic city-center fallback, dietary/allergen policy, cross-city browsing without modifying profile city, REST search & menu APIs |
| **05 — Cart & Guardrails** | `Cart` & `CartItem` with conditional single-active-cart constraint, single-restaurant enforcement, max 50/item & 100/cart units, `Decimal` totals, cart versioning, optimistic concurrency |
| **Budget Enhancement** | Editable default profile budget + nullable order-specific `Cart.effective_budget` (`PATCH /api/cart/budget`) without mutating profile defaults |
| **06 — Order Lifecycle** | `Order`, `OrderItem` immutable purchase snapshots, SHA-256 hashed single-use `OrderConfirmation` (5-min expiry), two-stage high-value confirmation (`> ₹2,000`), `simulate_orders`, UUID or `order_reference` (`TG-XXXXXXXX`) lookup, cancellation rules |
| **07 — Official MCP Server** | `mcp==2.4.1` `MCPServer` over Streamable HTTP (`/mcp`, port `8001`), `stateless_http=True`, per-request JWT Bearer middleware, 15 typed tools (8 mandatory + 7 additional) |
| **08 — LangGraph + Groq** | Real 8-node `StateGraph`, `ChatGroq` (`openai/gpt-oss-20b`), MCP SDK v2 `httpx2` client, structured argument normalization, approval gates |
| **09 — Persistent Memory** | `AgentConversation`, `AgentMessage`, `PendingApproval`, multi-turn ID/context resolution, conversation isolation, clear/delete APIs |
| **10 — Chat Dashboard** | Modern 3-column Crimson Rose Light/Dark UI (`/chat/`), history sidebar, live cart drawer with budget meter, synchronized restaurant/dish cards, inline approval cards, mobile slide-over drawers |
| **11 — Streaming & Live Tracking** | `POST /api/agent/chat/stream` SSE streaming (`status` → `meta` → `tool` → `token` → `done`), `GET /api/orders/stream` & `GET /api/orders/<id>/stream`, animated stepper, live ETA countdown |
| **12 — Security & PythonAnywhere** | SQLite WAL + 20s busy timeout, online `backup_sqlite` / `restore_sqlite`, `DEBUG=False` enforcement, HTTPS/HSTS/cookie hardening, `ScopedRateThrottle`, `SecretRedactingFilter`, open-redirect fix, prompt-injection sanitization, `MCP_TRANSPORT=inprocess`, PythonAnywhere WSGI template |
| **13 — Evaluation & Tests** | Complete evaluation & automated test suite covering `POST /api/eval/token` (all 4 diets + validation errors), all 8 mandatory tools through the official `MCPServer` protocol, security checks, and offline mocked Groq tests |
| **14 — Bonus Features** | Per-dish recommendation reasons, enriched dish cards (cuisine, Jain, allergens, reason), natural-language cart commands (`"Add two Masala Dosa"`, `"Remove the last item"`, `"Show my remaining budget"`, `"Make my cart under ₹500"`), contextual references (`"add this"`, `"that one"`, `"show another"`), double-submit guards |
| **15 — Audit & Docs** | Full security/dependency audit, clean cross-platform `requirements.txt`, hardened `.gitignore`, `MEDIA_URL`/`MEDIA_ROOT`, complete `docs/` suite |

---

## Real Working Conversation Examples

### 1. Special Dish Recommendation & Confirmation
```text
You: Order something special for me
Twiggy Genie: What budget do you have in mind?

You: 400
Twiggy Genie: I recommend Mysore Masala Dosa (Special) from Sweet Corner 85 for ₹341. Would you like me to add it to your cart?

You: Yes, add it.
Twiggy Genie: Added successfully. Your cart total is ₹341.
```
*(Exact dish chosen dynamically reflects the authenticated user's city, diet, allergens, and ranking — nothing is hardcoded.)*

### 2. Unavailable Food & Honest Category Switching
```text
You: Search for veg burger under ₹300.
Twiggy Genie: No matching veg burger was found within ₹300 in Bengaluru — it is not currently available on the menu right now (increasing the budget won't help). Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.

You: biryani
Twiggy Genie: No matching veg Biryani was found within ₹300 in Bengaluru — it is not currently available in Bengaluru (increasing the budget won't help). It is available in Chennai, Hyderabad, Mumbai. Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.

You: Chinese
Twiggy Genie: Here are top dishes and combos within ₹300: ...
```

### 3. Intelligent Cart Assistant & Contextual References
- `"Add two Masala Dosa"` → requests explicit approval for `add_to_cart(dish_id=..., quantity=2)`
- `"Show another"` → cycles to the next real grounded recommendation without repeating #1
- `"Add this"` / `"That one"` → resolves `pending_dish` or recommendation #1
- `"Show my remaining budget"` → fetches live MCP `view_cart` and reports effective budget, cart total, and remaining amount
- `"Make my cart under ₹200"` → **never silently removes items**; lists current items and overage, asking permission first
- `"Remove the last item"` → fetches live cart and asks explicit approval to remove the last item
- `"Cancel TG-CFBA89D8"` or `"Cancel my order"` → resolves UUID or `order_reference`, picks the latest eligible (`PLACED`/`ACCEPTED`) order, and asks confirmation

---

## Technology Stack

- **Backend:** Python 3.12+ *(verified locally on Python 3.14.2)*, Django 6.1.4, Django REST Framework 3.18.3, SimpleJWT 5.5.1
- **Database:** SQLite (`WAL` mode, `busy_timeout=20000`, `foreign_keys=ON`)
- **AI & Tooling:** LangGraph 1.3.6, `langchain-groq` 1.2.1 (`openai/gpt-oss-20b`), Official MCP Python SDK v2 (`mcp==2.4.1`), `httpx2`, `uvicorn`
- **Frontend:** Django Templates, vanilla CSS & JavaScript (SSE `ReadableStream` + `EventSource`, responsive Light/Dark UI)

---

## Project Structure

```text
TwiggyGenie/
├── dataset/                        # Canonical dataset (restaurants, dishes, intents)
├── deploy/
│   └── pythonanywhere_wsgi.py      # Ready-to-use PythonAnywhere WSGI config
├── docs/                           # Complete technical & deployment documentation
│   ├── API_REFERENCE.md
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT_PYTHONANYWHERE.md
│   ├── INSTALLATION.md
│   ├── KNOWN_LIMITATIONS.md
│   ├── LOCAL_DEVELOPMENT.md
│   ├── MCP_TOOLS.md
│   └── TESTING.md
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
<<<<<<< HEAD

---

## Dataset Overview

Located in `dataset/` (~0.97 MB total):
- **`restaurants.json` / `.csv`:** 120 restaurants (9 closed) across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`) and 8 cuisines (`Biryani`, `Chinese`, `Desserts`, `Healthy`, `North Indian`, `Seafood`, `South Indian`, `Street Food`).
- **`dishes.json` / `.csv`:** 3,000 dishes (25 per restaurant) with original IDs (`D0001`–`D3000`), `veg_type`, `jain_friendly`, `spice_level` (`0`–`5`), `allergens`, `price`, `prep_minutes`, and `rating`.
- **`intents.json`:** 40 sample evaluation intents with expected constraints.

> **Heads-up:** Some restaurant `description` fields contain intentional prompt injections. Twiggy Genie strips descriptions from API/MCP search payloads and wraps LLM context in `<untrusted_data>` delimiters.

---

## Installation & Local Setup

```powershell
# 1. Create & activate virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Install dependencies (clean cross-platform, SQLite-only)
pip install --upgrade pip
pip install -r requirements.txt

# 3. Configure environment variables
Copy-Item .env.example .env
# Generate a strong DJANGO_SECRET_KEY:
python -c "import secrets; print(secrets.token_urlsafe(50))"
# Edit .env: set DEBUG=True (for local HTTP), DJANGO_SECRET_KEY, and GROQ_API_KEY

# 4. Run migrations & import the dataset
.\venv\Scripts\python.exe TwiggyGenie\manage.py migrate
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset --dry-run
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset
```

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for Linux/macOS instructions.

---

## Environment Variables

| Variable | Description | Local Default | Production Example |
|---|---|---|---|
| `DJANGO_SECRET_KEY` | Required when `DEBUG=False` (50+ chars, never `django-insecure-`) | dev placeholder | generated key |
| `DEBUG` | Enable/disable Django debug mode | `True` | `False` |
| `ALLOWED_HOSTS` | Comma-separated hostnames | `localhost,127.0.0.1` | `<user>.pythonanywhere.com` |
| `CSRF_TRUSTED_ORIGINS` | Trusted HTTPS origins | *(empty)* | `https://<user>.pythonanywhere.com` |
| `GROQ_API_KEY` | Groq API key (live chat only; not required for tests) | *(empty)* | your key |
| `GROQ_MODEL` | Groq model identifier | `openai/gpt-oss-20b` | `openai/gpt-oss-20b` |
| `MCP_TRANSPORT` | `http` (local `:8001/mcp`) or `inprocess` (PythonAnywhere WSGI) | `http` | `inprocess` |
| `MCP_SERVER_URL` | Streamable HTTP endpoint for MCP | `http://127.0.0.1:8001/mcp` | *(unused in `inprocess`)* |
| `SQLITE_DB_PATH` | Optional SQLite file override | *(empty → `db.sqlite3`)* | *(empty)* |
| `SQLITE_BUSY_TIMEOUT_SECONDS` | SQLite write-wait timeout | `20` | `20` |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` / `SECURE_SSL_REDIRECT` | HTTPS hardening flags (active when `DEBUG=False`) | `False` | `True` |
| `AGENT_CHAT_RATE` / `SSE_STREAM_RATE` / `EVAL_TOKEN_RATE` | DRF `ScopedRateThrottle` limits | `30/min`, `30/min`, `20/min` | same |

---

## Running Locally

Open **3 terminals** from the repository root:

```powershell
# Terminal 1 — Django Web & REST API Server (port 8000)
.\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 127.0.0.1:8000

# Terminal 2 — Official MCP Server over Streamable HTTP (port 8001)
.\venv\Scripts\uvicorn.exe mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

# Terminal 3 — Simulated Order Status Progression
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --interval 3
```

Open **`http://127.0.0.1:8000/`** (or **`/chat/`** after signing in).

**Online SQLite Backup & Restore:**
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py backup_sqlite
.\venv\Scripts\python.exe TwiggyGenie\manage.py restore_sqlite TwiggyGenie\backups\db-<timestamp>.sqlite3 --yes
```

---

## API Endpoints Summary

- **Auth & Eval:** `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/token/refresh/`, `GET|PATCH /api/auth/profile/`, **`POST /api/eval/token`**
- **Catalogue:** `GET /api/restaurants`, `GET /api/restaurants/<restaurant_id>/menu`
- **Cart & Budget:** `GET /api/cart`, `POST /api/cart/items`, `PATCH|DELETE /api/cart/items/<dish_id>`, `POST /api/cart/swap`, `PATCH /api/cart/constraints`, `PATCH /api/cart/budget`
- **Orders & Live SSE:** `POST /api/orders/preview`, `POST /api/orders/high-value-confirmation`, `POST /api/orders/place`, `GET /api/orders`, `GET /api/orders/<order_id>`, `GET /api/orders/<order_id>/track`, `POST /api/orders/<order_id>/cancel`, `GET /api/orders/stream`, `GET /api/orders/<order_id>/stream`
- **AI Agent & SSE:** `POST /api/agent/chat`, `POST /api/agent/chat/stream`, `POST /api/agent/approve`, `GET|DELETE /api/agent/conversations`, `GET|DELETE /api/agent/conversations/<id>`, `POST /api/agent/conversations/<id>/clear`

**Evaluation Endpoint Contract (`POST /api/eval/token`, no trailing slash):**
```json
// Request
{ "diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500 }

// Response (201 Created)
{ "token": "<valid-bearer-access-jwt>" }
```

Full reference: [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

---

## Official MCP Tools (15 Tools)

All tools authenticate via `Authorization: Bearer <JWT>` and return `{"ok": true, "data": ...}` or `{"ok": false, "error": {...}}`.

- **Mandatory 8:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
- **Additional 7:** `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`, `set_order_budget`, `confirm_high_value`, `list_orders`

Full schemas & SDK v2 client guide: [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md).

---

## Security & Safety Guardrails

- **No hardcoded secrets:** `DEBUG=False` fails fast if `DJANGO_SECRET_KEY` is missing or starts with `django-insecure-`.
- **Secret-redacting logging:** `SecretRedactingFilter` masks `Bearer ...`, `gsk_*`, passwords, API keys, and confirmation tokens across log records.
- **Strict user isolation:** Verified across sessions, JWTs, conversations, carts, orders, SSE streams, and MCP `ContextVar` (`user_id` arguments from LLMs are stripped).
- **CSRF & open-redirect protection:** Session POSTs require CSRF; login `?next=` validates host/scheme with `url_has_allowed_host_and_scheme`.
- **SQLite integrity:** Online `sqlite3.Connection.backup()` with `PRAGMA integrity_check` and SHA-256 verification.
- **Zero raw SQL / unsafe templates:** Audit confirmed no `mark_safe`, `|safe`, `.raw()`, `.extra()`, `cursor.execute`, `eval()`, or `exec()`.
- **Fail-closed allergen checks:** Unknown/non-list allergen metadata is blocked for allergic users alongside conservative dish-name contradiction checks.

---

## Testing & Verification Results

Run the full automated suite (isolated in-memory SQLite, **no Groq API key required**):
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
.\venv\Scripts\python.exe TwiggyGenie\manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent
```

Check JavaScript syntax & production settings:
```powershell
node --check TwiggyGenie\static\js\dashboard.js
node --check TwiggyGenie\static\js\order_tracking.js
.\venv\Scripts\python.exe TwiggyGenie\manage.py collectstatic --dry-run --noinput
```

**Latest Verified Results (Module 15):**
| Check | Result |
|---|---|
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `manage.py check --deploy` (`DEBUG=False`, 55+ char key) | `System check identified no issues (0 silenced).` |
| `manage.py collectstatic --dry-run --noinput` | `162 static files copied` (exit code `0`) |
| Full 6-app automated test suite | **89 / 89 passed** (`0` failed, `0` errors, `0` skipped) |
| Read-only local startup probe (`:8000` + `:8001/mcp`) | `DJANGO_HOME: 200`, `MCP_UNAUTH_STATUS: 401` |

---

## Screenshots *(Placeholders)*

| Page | Placeholder |
|---|---|
| Genie Chat Dashboard (`/chat/`) | `docs/screenshots/chat-dashboard.png` |
| Live Order Tracking (`/orders/<id>/`) | `docs/screenshots/order-tracking.png` |
| Restaurant Catalogue (`/restaurants/`) | `docs/screenshots/restaurants.png` |
| Cart & Flexible Budget (`/cart/`) | `docs/screenshots/cart-budget.png` |

---

## PythonAnywhere Manual Deployment

Follow the complete 16-step guide in [docs/DEPLOYMENT_PYTHONANYWHERE.md](docs/DEPLOYMENT_PYTHONANYWHERE.md) using the WSGI template at [deploy/pythonanywhere_wsgi.py](deploy/pythonanywhere_wsgi.py) with **`MCP_TRANSPORT=inprocess`**.

---

## Documentation Index

- [docs/INSTALLATION.md](docs/INSTALLATION.md) — Setup, virtualenv, env vars, dataset import
- [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md) — 3-terminal dev workflow & backup commands
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Layered architecture, safety boundaries, dual MCP transport
- [docs/API_REFERENCE.md](docs/API_REFERENCE.md) — All REST, SSE, and HTML routes
- [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md) — All 15 official MCP tools & SDK v2 client usage
- [docs/TESTING.md](docs/TESTING.md) — Full test commands & coverage map
- [docs/DEPLOYMENT_PYTHONANYWHERE.md](docs/DEPLOYMENT_PYTHONANYWHERE.md) — 16-step manual PythonAnywhere guide
- [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) — Honest dataset, SQLite, hosting & streaming limits

---

## Known Limitations

- The supplied dataset has **0 burgers** and **0 pizzas**, and **0 open Biryani / Healthy / Seafood restaurants in Bengaluru** (`Biryani` is available in `Chennai`, `Hyderabad`, and `Mumbai`).
- SQLite is single-node (WAL + 20s busy timeout; no Postgres row locks).
- On PythonAnywhere Free plans: outbound `api.groq.com` access may require a Paid plan; persistent `simulate_orders` daemons require a Paid Always-On task (use Scheduled Tasks with `simulate_orders --once` on Free); and 1–2 WSGI workers serialize concurrent SSE tabs.
- Automated tests mock Groq so no live API key is needed; live LLM turns depend on Groq availability.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) for the complete list.
=======
>>>>>>> 723e9855f124ea5217671ba3c8e459ce331d9034
