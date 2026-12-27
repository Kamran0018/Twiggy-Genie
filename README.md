# Twiggy Genie

An AI-powered food ordering platform built with **Django**, **Django REST Framework**, **SimpleJWT**, **Official MCP Python SDK v2**, **LangGraph**, and **Groq**, backed by **SQLite** with deterministic dietary, allergen, budget, and confirmation safety guardrails.

## Problem Statement
LLM ordering assistants frequently hallucinate menu items, leak user data, weaken dietary/allergen restrictions, or place unintended orders. Twiggy Genie isolates all commerce mutations behind deterministic Python services and an authenticated official MCP server, requiring explicit user confirmation before any state mutation or order placement.

## Key Features
- **Authentication & Profiles (`accounts`):** Custom user model, session-based web UI, JWT REST APIs, diet (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergen normalization, city defaults, and the mandatory evaluation endpoint `POST /api/eval/token`.
- **Catalogue & Search (`restaurants` + `commerce`):** Idempotent import of the supplied dataset (120 restaurants, 9 closed, 6 cities, 3,000 dishes), Haversine ETA estimation, cross-city browsing without mutating profile city, fail-closed allergen checks, and prompt-injection exclusion.
- **Cart & Flexible Budget (`carts`):** Deterministic safety guardrails, single-restaurant enforcement, max item/cart unit limits, optimistic cart versioning, and optional order-specific budget (`PATCH /api/cart/budget`).
- **Order Lifecycle (`orders`):** Single-use hashed confirmation tokens, two-stage high-value confirmation (`> ₹2,000`), immutable purchase snapshots, UUID or human-readable `order_reference` (`TG-XXXXXXXX`) lookup, status simulator (`simulate_orders`), and cancellation rules.
- **Official MCP Server (`mcp_server`):** Built with `mcp==2.4.1` `MCPServer` over Streamable HTTP (`/mcp`, port `8001`) plus authenticated in-process mode (`MCP_TRANSPORT=inprocess`) for PythonAnywhere WSGI hosts. Exposes 15 typed tools (8 mandatory + 7 additional).
- **LangGraph + Groq AI Agent (`ai_agent`):** Multi-turn persistent conversations (`AgentConversation`, `AgentMessage`, `PendingApproval`), strict food/diet/budget state tracking, natural-language cart commands (`"Add two Masala Dosa"`, `"Remove the last item"`, `"Show my remaining budget"`, `"Make my cart under ₹500"`), contextual references (`"add this"`, `"show another"`, `"anything"`), SSE chat streaming, and explicit approval gates.
- **Live Order Tracking & Chat Dashboard:** Modern responsive Crimson Rose Light/Dark chat dashboard (`/chat/`), SSE progressive chat stream (`POST /api/agent/chat/stream`), live order tracking SSE endpoints (`GET /api/orders/stream`, `GET /api/orders/<order_id>/stream`), animated stepper, and ETA countdown.
- **Security & SQLite Production Readiness:** WAL mode + 20s busy timeout, online SQLite `backup_sqlite` / `restore_sqlite` commands, secret-redacting log filter, rate limiting (`ScopedRateThrottle`), open-redirect protection, CSRF enforcement, and PythonAnywhere deployment template.

## Technology Stack
- **Backend:** Python 3.12+ (tested locally on Python 3.14.2), Django 6.1.4, Django REST Framework 3.18.3, SimpleJWT 5.5.1
- **Database:** SQLite (`WAL`, `busy_timeout=20s`, `foreign_keys=ON`)
- **AI & Tool Protocol:** LangGraph 1.3.6, `langchain-groq` 1.2.1 (`openai/gpt-oss-20b`), Official MCP SDK v2 (`mcp==2.4.1`), `httpx2`, `uvicorn`
- **Frontend:** Django Templates, vanilla CSS & JavaScript (SSE `ReadableStream` + `EventSource`, responsive Light/Dark UI)

## Architecture Overview
```text
Browser UI (/chat/, /orders/, /cart/, /restaurants/)
        │  (Session/CSRF or JWT Bearer)
        ▼
Django WSGI App (TwiggyGenie)
  ├── REST APIs (/api/auth/*, /api/eval/token, /api/restaurants, /api/cart/*, /api/orders/*)
  ├── SSE Streams (POST /api/agent/chat/stream, GET /api/orders/stream, GET /api/orders/<id>/stream)
  └── LangGraph Agent (ai_agent) ── Groq (openai/gpt-oss-20b)
          │  (MCP_TRANSPORT=http → :8001/mcp  OR  MCP_TRANSPORT=inprocess on WSGI)
          ▼
  Official MCP Server (mcp_server, JWT Bearer Auth, 15 tools)
          │
          ▼
  Shared Services (commerce, carts, orders) ──► SQLite (db.sqlite3)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full details.

## Project Folder Structure
```text
TwiggyGenie/
├── dataset/                    # Supplied canonical dataset (restaurants/dishes/intents)
├── deploy/
│   └── pythonanywhere_wsgi.py  # Ready-to-use PythonAnywhere WSGI config template
├── docs/                       # Complete module, API, MCP, testing & deployment docs
├── TwiggyGenie/                # Django project root (contains manage.py)
│   ├── accounts/               # Custom User, UserProfile, auth UI, JWT APIs, /api/eval/token
│   ├── ai_agent/               # LangGraph agent, Groq client, MCP client/transport, chat UI, SSE
│   ├── carts/                  # Cart, CartItem, budget & safety guardrails
│   ├── commerce/               # Shared catalogue, diet/allergen policy, ETA, safety utils
│   ├── mcp_server/             # Official MCP SDK v2 server (Streamable HTTP + smoke test)
│   ├── orders/                 # Orders, confirmations, simulator, live SSE, SQLite backup/restore
│   ├── restaurants/            # Restaurant & Dish models, import_dataset, search/menu APIs
│   ├── static/                 # CSS & JS (style.css, dashboard.css/js, order_tracking.js, app.js)
│   ├── templates/              # Responsive Django templates
│   └── TwiggyGenie/            # settings.py, urls.py, wsgi.py, asgi.py, db_sqlite.py, logging_utils.py
├── .env.example                # Placeholder-only environment template
├── .gitignore
├── requirements.txt            # Cross-platform SQLite + Django + MCP + LangGraph pins
└── README.md
```

## Quick Start
1. **Install & configure:** See [docs/INSTALLATION.md](docs/INSTALLATION.md).
2. **Environment variables:** Copy `.env.example` to `.env` and fill in `DJANGO_SECRET_KEY` and `GROQ_API_KEY`.
3. **Database & dataset:**
   ```powershell
   .\venv\Scripts\python.exe TwiggyGenie\manage.py migrate
   .\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset
   ```
4. **Run locally (3 terminals):** See [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md).
   ```powershell
   .\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 127.0.0.1:8000
   .\venv\Scripts\uvicorn.exe mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001
   .\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --interval 3
   ```

## Evaluation Endpoint
`POST /api/eval/token` (no trailing slash) — creates a fresh isolated evaluation user and returns `{"token": "<access_jwt>"}`:
```json
{
  "diet": "veg",
  "allergens": [],
  "city": "Bengaluru",
  "budget": 500
}
```
Full endpoints: [docs/API_REFERENCE.md](docs/API_REFERENCE.md) · MCP tools: [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md).

## Testing
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent
```
Details: [docs/TESTING.md](docs/TESTING.md).

## Screenshots
- *Chat Dashboard (`/chat/`)* — placeholder: `docs/screenshots/chat-dashboard.png`
- *Live Order Tracking (`/orders/<id>/`)* — placeholder: `docs/screenshots/order-tracking.png`
- *Restaurant Catalogue (`/restaurants/`)* — placeholder: `docs/screenshots/restaurants.png`

## Deployment & Limitations
- Manual PythonAnywhere deployment guide: [docs/DEPLOYMENT_PYTHONANYWHERE.md](docs/DEPLOYMENT_PYTHONANYWHERE.md)
- Known limitations: [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md)
