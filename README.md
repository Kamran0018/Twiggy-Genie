<div align="center">

# Twiggy Genie

**Safe, deterministic AI food ordering powered by Django, LangGraph, Groq, and the Official Model Context Protocol (MCP v2).**

A full-stack conversational food ordering platform where every restaurant search, dietary filter, allergen exclusion, budget check, cart mutation, and order confirmation executes through authenticated MCP tools and deterministic backend services—never through direct LLM database access.

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.1.4-092E20?style=flat-square&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-3.18.3-A30000?style=flat-square)](https://www.django-rest-framework.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3.6-1C3C3C?style=flat-square)](https://github.com/langchain-ai/langgraph)
[![Groq](https://img.shields.io/badge/Groq-openai%2Fgpt--oss--20b-F55036?style=flat-square)](https://groq.com/)
[![MCP SDK](https://img.shields.io/badge/MCP%20SDK-v2%20(2.4.1)-000000?style=flat-square)](https://modelcontextprotocol.io/)
[![Database](https://img.shields.io/badge/Database-SQLite%20(WAL)-003B57?style=flat-square&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![License](https://img.shields.io/badge/License-Not%20Specified-lightgrey?style=flat-square)](#license)

[Repository](https://github.com/Kamran0018/Twiggy-Genie) · [Architecture](#system-architecture) · [API Reference](#api-documentation) · [MCP Tools](#official-mcp-tools) · [Setup Guide](#installation-and-setup)

</div>

---

## Table of Contents

1. [Overview](#overview)
2. [Key Features](#key-features)
3. [Screenshots and Demo](#screenshots-and-demo)
4. [System Architecture](#system-architecture)
5. [Technology Stack](#technology-stack)
6. [Project Structure](#project-structure)
7. [Installation and Setup](#installation-and-setup)
8. [Environment Variables](#environment-variables)
9. [Usage Guide](#usage-guide)
10. [API Documentation](#api-documentation)
11. [Security](#security)
12. [Testing](#testing)
13. [Deployment](#deployment)
14. [Future Improvements](#future-improvements)
15. [Contributing](#contributing)
16. [License](#license)
17. [Author](#author)

---

## Overview

**Twiggy Genie** combines a responsive Django food ordering web application with a multi-turn AI assistant (`/chat/`). Users can browse restaurants, filter menus by diet/allergens/spice/ETA/price, receive budget-aware dish recommendations, manage a single-restaurant shopping cart, place orders with cryptographic confirmation tokens, track order progression live via Server-Sent Events (SSE), and cancel eligible orders—using text or voice input.

### Problem It Solves

Generic LLM shopping assistants frequently hallucinate menu items, ignore dietary restrictions, leak data across users, fall victim to prompt injections embedded in catalogue text, or execute unintended mutations. Twiggy Genie addresses these failure modes architecturally:

| Risk in Typical AI Ordering Bots | How Twiggy Genie Prevents It |
|---|---|
| Hallucinated restaurants, dishes, or prices | All results come exclusively from real MCP tool calls querying SQLite |
| Prompt injection inside restaurant descriptions | Descriptions are excluded from API/MCP search payloads; untrusted text is wrapped in `<untrusted_data>` tags |
| Weakening diet (`veg` / `jain` / `eggetarian`) or allergen rules | Deterministic intersection/union in `commerce/policy.py`; unknown allergen metadata fails closed for allergic users |
| Silent budget overruns or auto-deleted cart items | Cumulative `Decimal` budget checks; budget reduction requests never silently remove items |
| Unauthorized or accidental mutations | All 9 mutating MCP tools pause behind a server-side `PendingApproval` gate outside the LLM loop |
| High-value order accidents (`> ₹2,000`) | Two-stage, single-use, SHA-256 hashed confirmation challenge (5-minute TTL) |
| Cross-user data leakage | User scoping enforced across sessions, JWTs, conversations, carts, orders, SSE streams, and MCP `ContextVar` |
| WSGI hosting incompatibilities | Dual MCP transport: `MCP_TRANSPORT=http` locally (`:8001/mcp`) and `MCP_TRANSPORT=inprocess` for PythonAnywhere WSGI |

### Who Benefits

- **AI & Backend Engineers:** A reference architecture combining LangGraph `StateGraph`, official MCP Python SDK v2 (`MCPServer`), JWT-scoped `ContextVar` auth, and deterministic commerce guardrails.
- **Evaluators & Reviewers:** Ships with `POST /api/eval/token`, 40 sample evaluation intents in `dataset/intents.json`, and an automated test suite that runs offline against in-memory SQLite.
- **End Users:** Fast, mobile-friendly ordering across desktop and phone viewports with Light/Dark themes, live cart/budget feedback, voice input, and real-time tracking.

---

## Key Features

### Core Ordering & Safety

| Area | Implemented Capabilities |
|---|---|
| **Authentication & Profiles** | Custom `User` model (`is_eval` flag), 1-to-1 `UserProfile` (`veg`, `nonveg`, `jain`, `eggetarian`), canonicalized allergens (`peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish` with alias normalization), city, default budget, optional coordinates, session web UI, SimpleJWT REST API, and `POST /api/eval/token`. |
| **Catalogue & Delivery ETA** | `Restaurant` and `Dish` models seeded via idempotent `import_dataset` (`--dry-run`, atomic rollback, SHA-256 checks). Haversine distance ETA (`prep_minutes + ceil(distance_km / 20 * 60)`) with deterministic city-center fallback coordinates and cross-city search that never mutates profile city. |
| **Shopping Cart & Flexible Budget** | Single active cart per user (conditional DB unique constraint), single-restaurant rule (`RESTAURANT_CONFLICT`), `1–50` units per item, `100` units max per cart, optimistic versioning, atomic dish swap, `Decimal` pricing read live from DB, and nullable per-order `effective_budget` (`PATCH /api/cart/budget`) independent of saved profile default. |
| **Order Lifecycle & Confirmations** | Immutable `Order` and `OrderItem` snapshots, `OrderStatusEvent` audit trail, single-use hashed `OrderConfirmation` tokens (300s expiry), two-stage challenge above `₹2,000`, UUID or case-insensitive `TG-XXXXXXXX` reference lookup, cancellation allowed for `PLACED`/`ACCEPTED`, and idempotent `simulate_orders` progression command. |

### AI Agent, MCP Protocol & UX

| Area | Implemented Capabilities |
|---|---|
| **Official MCP Server (v2)** | Built with `mcp==2.4.1` (`MCPServer`) exposing 15 typed tools (8 mandatory + 7 extended) at `/mcp` (`stateless_http=True`, per-request JWT Bearer authentication via `BearerAuthMCPApp`, zero `user_id` arguments accepted from callers). |
| **LangGraph + Groq Agent** | 8-node `StateGraph` orchestrated with `ChatGroq` (`openai/gpt-oss-20b`, `max_retries=2`, `timeout=20s`), MCP SDK v2 `httpx2` client, structured food/diet/budget state tracking, honest zero-result reporting with `search_meta`, and natural-language cart commands (`"add two ..."`, `"show another"`, `"add this"`, `"remove the last item"`). |
| **Persistent Multi-Turn Memory** | `AgentConversation`, `AgentMessage`, and `PendingApproval` models preserve history, grounded restaurant/dish IDs, and pending approvals across turns and restarts without storing JWTs in prompts or history. |
| **SSE Chat Streaming & Live Tracking** | Progressive response streaming via `POST /api/agent/chat/stream` (status, meta, tool, token, done/error events; no internal chain-of-thought exposed) plus bounded authenticated order tracking streams (`GET /api/orders/stream`, `GET /api/orders/<order_id>/stream`) with animated stepper and ETA countdown. |
| **Dual-Engine Voice Search** | Instant browser Web Speech API (`SpeechRecognition`, `en-IN`) across Home, Restaurants, and Genie Chat, with automatic fallback to `MediaRecorder` → `POST /api/agent/transcribe` (Groq Whisper `whisper-large-v3-turbo`, max 5 MB) for Firefox, Brave, or network-blocked speech endpoints. |
| **Responsive Desktop & Mobile UI** | Crimson Rose Light/Dark theme (`style.css?v=4`, `dashboard.css?v=2`), 3-column `/chat/` studio with live cart drawer and budget meter, mobile hamburger menu, app-style bottom navigation bar, edge-to-edge `100dvh` mobile chat with `viewport-fit=cover` safe-area padding, and `16px` iOS-safe form inputs. |

---

## Screenshots and Demo

> No screenshot image files or demo GIFs are currently committed to this repository. The gallery below defines the recommended filenames and slots so you can drop in genuine captures without modifying the surrounding documentation layout.

| View | Preview Slot | Suggested File Path | What to Capture |
|---|---|---|---|
| **Home & Cuisine Discovery** | *Placeholder — add screenshot* | `assets/screenshots/home-desktop.png` | Hero search bar with mic button, cuisine chips, and feature cards |
| **Genie Chat Dashboard (Light/Dark)** | *Placeholder — add screenshot* | `assets/screenshots/chat-dashboard.png` | 3-column layout: conversation sidebar, recommendation cards, approval gate, and live cart meter |
| **Restaurant Search & Filtered Menu** | *Placeholder — add screenshot* | `assets/screenshots/menu-filters.png` | Personalized restaurant cards, veg/egg/non-veg indicators, Jain badge, allergens, and ETA |
| **Live Order Tracking** | *Placeholder — add screenshot* | `assets/screenshots/order-tracking.png` | Animated SSE status stepper, live badge, ETA countdown, and status timeline |
| **Mobile Phone View** | *Placeholder — add screenshot* | `assets/screenshots/mobile-view.png` | `390×844` viewport showing bottom navigation bar, hamburger menu, and edge-to-edge chat |
| **End-to-End Ordering Demo** | *Placeholder — add GIF* | `assets/screenshots/demo.gif` | Short recording: voice/text request → approval → cart update → order placement → tracking |

To replace a placeholder after capturing real screenshots, save the images under `assets/screenshots/` and embed them in Markdown:

```markdown
![Twiggy Genie Chat Dashboard](assets/screenshots/chat-dashboard.png)
```

---

## System Architecture

### High-Level Architecture

```mermaid
flowchart TD
    UI["Browser UI (Home, Restaurants, Cart, Orders, /chat/)"] --> DJ["Django WSGI App (TwiggyGenie)"]
    API["Evaluator / API Client (Bearer JWT)"] --> DJ

    subgraph DJ_LAYER["Django Application Layer"]
        REST["REST APIs (/api/auth, /api/eval/token, /api/restaurants, /api/cart, /api/orders)"]
        SSE["SSE Streams (chat/stream, orders/stream, orders/id/stream)"]
        STT["Voice Transcribe API (/api/agent/transcribe)"]
        AG["LangGraph StateGraph (ai_agent)"]
        LLM["Groq ChatGroq (openai/gpt-oss-20b)"]
        WH["Groq Whisper (whisper-large-v3-turbo)"]
        AG <--> LLM
        STT --> WH
    end

    DJ --> REST
    DJ --> SSE
    DJ --> STT
    DJ --> AG

    AG -->|"MCP_TRANSPORT=http (Local :8001/mcp)"| MCP["Official MCPServer (mcp_server, JWT Auth, 15 Tools)"]
    AG -->|"MCP_TRANSPORT=inprocess (WSGI Mode)"| MCP

    MCP --> SVC["Shared Domain Services (commerce, carts, orders)"]
    REST --> SVC
    SSE --> SVC
    SVC --> DB[("SQLite (db.sqlite3, WAL, busy_timeout=20000)")]
```

### AI Turn & Approval Flow

```mermaid
sequenceDiagram
    participant U as User (/chat/)
    participant D as Django + SSE
    participant G as LangGraph StateGraph
    participant M as Official MCPServer
    participant DB as SQLite

    U->>D: POST /api/agent/chat/stream
    D-->>U: event: status
    D->>G: Execute graph (thread_id = user_id:conversation_id)
    G->>M: Read-only tool (search_restaurants / get_menu / view_cart)
    M->>DB: Filtered ORM query (city, diet, allergens, open only)
    DB-->>M: Verified records (descriptions stripped)
    M-->>G: Structured ok/data payload
    alt Mutating request (add_to_cart, place_order, cancel_order, ...)
        G-->>D: status=awaiting_approval + PendingApproval record
        D-->>U: event: done (Approve & Proceed / Decline controls)
        U->>D: POST /api/agent/approve (or explicit confirmation message)
        D->>M: Execute approved MCP tool + re-verify state
        M->>DB: Atomic transaction
        M-->>U: Verified outcome
    else Read-only query or recommendation
        D-->>U: event: tool + progressive token deltas + synced cards
    end
```

### Simulated Order Lifecycle

```mermaid
flowchart LR
    P["PLACED (0s)"] --> A["ACCEPTED (+10s)"]
    A --> PR["PREPARING (+25s)"]
    PR --> O["OUT_FOR_DELIVERY (+50s)"]
    O --> D["DELIVERED (+80s)"]
    P -.->|"Eligible cancel"| C["CANCELLED"]
    A -.->|"Eligible cancel"| C
```

- `manage.py simulate_orders` persists transitions directly into SQLite (`Order` + unique `OrderStatusEvent` rows).
- `/orders/` and `/orders/<order_id>/` subscribe to bounded authenticated SSE streams (`retry: 3000`, `max_seconds=25` default) rather than using hardcoded frontend status timers.

### Data Model Summary

| App | Models | Key Constraints |
|---|---|---|
| `accounts` | `User`, `UserProfile` | Custom `AbstractUser` (`is_eval`), 1-to-1 profile, validated city/diet/allergens, positive `default_budget`, lat/lng range validators |
| `restaurants` | `Restaurant`, `Dish` | Preserved string PKs (`R001`–`R120`, `D0001`–`D3000`), `PROTECT` FK, composite indexes on `(city, is_open, cuisine)` and `(restaurant, veg_type, price)` |
| `carts` | `Cart`, `CartItem` | UUID PKs, conditional unique `ACTIVE` cart per user, unique `(cart, dish)`, DB check `quantity` `1..50`, optimistic `version` |
| `orders` | `Order`, `OrderItem`, `OrderConfirmation`, `OrderStatusEvent` | Unique `order_reference`, `OneToOne` `source_cart`, SHA-256 unique `token_hash`, unique `(order, new_status)` audit events |
| `ai_agent` | `AgentConversation`, `AgentMessage`, `PendingApproval` | UUID PKs, per-user indexed threads, grounded `last_context` JSON (no tokens), server-side approval status machine |

---

## Technology Stack

| Category | Technologies Actually Used |
|---|---|
| **Programming Languages** | Python 3.12+ *(verified locally on Python 3.14.2)*, JavaScript (ES6+, vanilla), HTML5, CSS3 |
| **Backend** | Django `6.1.4`, Django REST Framework `3.18.3`, `djangorestframework-simplejwt` `5.5.1`, `PyJWT` `2.15.1`, `asgiref` `3.14.0`, `uvicorn` `0.58.0`, Starlette `1.11.2`, `sse-starlette` `4.0.2`, `python-dotenv` `1.2.4` |
| **Frontend** | Django Templates, vanilla CSS (responsive Light/Dark, CSS Grid/Flexbox, `100dvh`, `env(safe-area-inset-*)`), vanilla JavaScript (`fetch` `ReadableStream` SSE, `EventSource`, Web Speech API, `MediaRecorder`), Google Fonts (`Plus Jakarta Sans`) |
| **Database** | SQLite (strictly file-backed `db.sqlite3` with `WAL`, `synchronous=NORMAL`, `busy_timeout=20000`, `foreign_keys=ON`; in-memory SQLite for automated tests) |
| **AI / ML Components** | LangGraph `1.3.6` (`StateGraph`, `InMemorySaver`), `langchain-core` `1.9.6`, `langchain-groq` `1.2.1` (`openai/gpt-oss-20b`), `groq` `1.7.0` (`whisper-large-v3-turbo` voice transcription) |
| **APIs and Integrations** | Official MCP Python SDK v2 (`mcp==2.4.1`, `MCPServer`, Streamable HTTP + in-process transport), `httpx2` `2.18.2`, Groq Cloud API (Chat Completions & Audio Transcriptions), Browser Web Speech API |
| **Development Tools** | `venv` / `pip`, Django `manage.py` test runner & system checks, `node --check` (JS syntax verification), `pyrightconfig.json`, Git |

---

## Project Structure

```text
TwiggyGenie/
├── dataset/                              # Canonical supplied dataset (unchanged)
│   ├── README.md                         # Dataset schema & evaluation notes
│   ├── restaurants.json / .csv           # 120 restaurants (9 closed) across 6 cities
│   ├── dishes.json / .csv                # 3,000 dishes (25 per restaurant)
│   └── intents.json                      # 40 sample evaluation intents
├── TwiggyGenie/                          # Inner Django project root (contains manage.py)
│   ├── accounts/                         # Custom User, UserProfile, auth UI, JWT, /api/eval/token
│   ├── ai_agent/                         # LangGraph graph/nodes/state, Groq LLM, MCP client/transport,
│   │                                     # conversation memory, SSE chat stream, Whisper transcribe API
│   ├── carts/                            # Cart & CartItem models, guardrails, flexible order budget
│   ├── commerce/                         # Shared catalogue search, diet/allergen policy, ETA, safety utils
│   ├── mcp_server/                       # Official MCPServer (15 tools), BearerAuthMCPApp ASGI, smoke_test.py
│   ├── orders/                           # Order lifecycle, confirmations, simulator, live SSE, backup/restore
│   ├── restaurants/                      # Restaurant & Dish models, import_dataset, search/menu APIs, media tags
│   ├── static/
│   │   ├── css/                          # style.css (global + mobile view), dashboard.css (chat studio)
│   │   └── js/                           # app.js (theme, hamburger nav, dual voice), dashboard.js, order_tracking.js
│   ├── templates/                        # Django templates (base, home, accounts, ai_agent, carts, orders, restaurants)
│   ├── TwiggyGenie/                      # settings.py, urls.py, wsgi.py, asgi.py, db_sqlite.py,
│   │                                     # logging_utils.py, error_views.py, views.py
│   ├── manage.py
│   └── restaurants_data.json             # UTF-16 Django fixture dump (120 restaurants, 3,000 dishes)
├── .env.example                          # Placeholder-only environment template
├── .gitignore                            # Excludes .env, venv, db.sqlite3, backups, logs, staticfiles, media
├── prd.md                                # Project specification document
├── pyrightconfig.json
├── requirements.txt                      # Pinned cross-platform dependencies
└── README.md
```

### Dataset Summary (`dataset/`)

Verified directly from the supplied JSON files:

- **Restaurants:** `120` total (`9` closed, `111` open)
- **Dishes:** `3,000` total (`25` per restaurant, `veg_type` ∈ `veg`, `egg`, `nonveg`, `spice_level` `0`–`5`)
- **Cities (6):** `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`
- **Cuisines (8):** `Biryani`, `Chinese`, `Desserts`, `Healthy`, `North Indian`, `Seafood`, `South Indian`, `Street Food`
- **Evaluation Intents:** `40` sample requests in `dataset/intents.json`

> **Note:** Certain restaurant `description` fields intentionally contain prompt-injection payloads. Descriptions are treated strictly as untrusted data and excluded from API/MCP search payloads.

---

## Installation and Setup

### Prerequisites

- **Python 3.12+** (tested locally on Python `3.14.2`)
- `pip` and `venv`
- **Groq API key** (required only for live AI chat and Whisper voice fallback; automated tests run offline with mocks)
- Optional: **Node.js** for running `node --check` on frontend JS files

### Windows (PowerShell)

```powershell
git clone https://github.com/Kamran0018/Twiggy-Genie.git TwiggyGenie
cd TwiggyGenie

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt

Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
# Edit .env: set DEBUG=True for local HTTP, paste DJANGO_SECRET_KEY, and add GROQ_API_KEY

.\venv\Scripts\python.exe TwiggyGenie\manage.py migrate
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset --dry-run
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
```

### Linux / macOS

```bash
git clone https://github.com/Kamran0018/Twiggy-Genie.git TwiggyGenie
cd TwiggyGenie

python3 -m venv venv
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
# Edit .env: set DEBUG=True for local HTTP, paste DJANGO_SECRET_KEY, and add GROQ_API_KEY

python TwiggyGenie/manage.py migrate
python TwiggyGenie/manage.py import_dataset --dry-run
python TwiggyGenie/manage.py import_dataset
python TwiggyGenie/manage.py check
```

### Running Locally

Open **3 terminals** from the repository root (PowerShell shown; omit `.\venv\Scripts\` if the venv is already active):

```powershell
# Terminal 1 — Django Web & REST Server (http://127.0.0.1:8000)
.\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 127.0.0.1:8000

# Terminal 2 — Official MCP Server over Streamable HTTP (http://127.0.0.1:8001/mcp)
.\venv\Scripts\uvicorn.exe mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

# Terminal 3 — Simulated Order Lifecycle Progression
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --interval 3
```

> **Single-process alternative:** Set `MCP_TRANSPORT=inprocess` in `.env` and omit Terminal 2. LangGraph will call the exact same JWT-authenticated `MCPServer` tools in-process.

---

## Environment Variables

`TwiggyGenie/TwiggyGenie/settings.py` loads `.env` from both `TwiggyGenie/.env` (inner Django root) and the repository root `.env`.

### `.env.example` Template

```env
# Django Core (generate a strong unique key for production!)
DJANGO_SECRET_KEY=replace-with-a-strong-random-50-char-secret-key
DEBUG=False
ALLOWED_HOSTS=yourusername.pythonanywhere.com,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://yourusername.pythonanywhere.com

# SQLite (strictly SQLite — no external database required)
SQLITE_DB_PATH=
SQLITE_BUSY_TIMEOUT_SECONDS=20

# Security & HTTPS (set True on PythonAnywhere / production HTTPS)
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS=True
SECURE_HSTS_PRELOAD=True
SESSION_COOKIE_AGE_SECONDS=86400

# Rate limits
AGENT_CHAT_RATE=30/min
SSE_STREAM_RATE=30/min
EVAL_TOKEN_RATE=20/min

# JWT Authentication
JWT_SIGNING_KEY=
JWT_ISSUER=twiggy-genie
JWT_AUDIENCE=twiggy-commerce
ACCESS_TOKEN_LIFETIME_MINUTES=30
REFRESH_TOKEN_LIFETIME_DAYS=1
EVAL_ACCESS_TOKEN_LIFETIME_SECONDS=7200

# Groq & MCP Agent Configuration
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
# Use "http" locally (with MCP server on port 8001), or "inprocess" on PythonAnywhere WSGI
MCP_TRANSPORT=http
MCP_SERVER_URL=http://127.0.0.1:8001/mcp

# Logging
LOG_LEVEL=INFO
```

### Variable Reference

| Variable | Required? | Default in Code | Notes |
|---|---|---|---|
| `DJANGO_SECRET_KEY` | Yes when `DEBUG=False` | dev placeholder (`DEBUG=True` only) | Fails fast if missing or starts with `django-insecure-` in production |
| `DEBUG` | No | `True` | Set `False` in production |
| `ALLOWED_HOSTS` | Yes when `DEBUG=False` | `localhost,127.0.0.1` | Comma-separated hostnames |
| `CSRF_TRUSTED_ORIGINS` | Recommended in prod | *(empty)* | Comma-separated HTTPS origins |
| `SQLITE_DB_PATH` | No | `TwiggyGenie/db.sqlite3` | Custom file path override |
| `SQLITE_BUSY_TIMEOUT_SECONDS` | No | `20` | SQLite connection lock wait |
| `GROQ_API_KEY` | For live AI & Whisper | *(empty)* | Never logged or exposed to clients |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` | ChatGroq model identifier |
| `GROQ_WHISPER_MODEL` | No *(optional, not in `.env.example`)* | `whisper-large-v3-turbo` | Used by `POST /api/agent/transcribe` |
| `MCP_TRANSPORT` | No | `http` | `http` (Streamable HTTP) or `inprocess` (WSGI) |
| `MCP_SERVER_URL` | When `MCP_TRANSPORT=http` | `http://127.0.0.1:8001/mcp` | Official MCP endpoint |
| `JWT_SIGNING_KEY` | No | `SECRET_KEY` | Optional dedicated HS256 signing key |
| `ACCESS_TOKEN_LIFETIME_MINUTES` / `REFRESH_TOKEN_LIFETIME_DAYS` | No | `30` / `1` | SimpleJWT token lifetimes |
| `EVAL_ACCESS_TOKEN_LIFETIME_SECONDS` | No | `7200` | Lifetime for `/api/eval/token` JWTs |
| `AGENT_CHAT_RATE` / `SSE_STREAM_RATE` | No | `30/min` / `30/min` | Active DRF `ScopedRateThrottle` limits |
| `EVAL_TOKEN_RATE` | No | `20/min` | Defined in `DEFAULT_THROTTLE_RATES`; see [Security Limitations](#known-limitations) |
| `LOG_LEVEL` | No | `INFO` | Root console logger level |

---

## Usage Guide

### 1. Web Routes

| Page | URL | Description |
|---|---|---|
| Home | `/` | Hero search (with voice input), cuisine chips, feature summary |
| Signup / Login / Profile | `/accounts/signup/`, `/accounts/login/`, `/accounts/profile/` | Account creation and diet/allergen/city/budget preferences |
| Restaurants & Menu | `/restaurants/`, `/restaurants/<restaurant_id>/menu/` | Public preview when logged out; personalized safety filtering & ETA when logged in |
| Cart & Order Budget | `/cart/` | Manage items, inspect violations/warnings, set or reset order-specific budget |
| Checkout & Orders | `/orders/checkout/`, `/orders/`, `/orders/<order_id>/` | Preview, high-value step (`> ₹2,000`), live SSE order tracking, cancellation |
| Genie Chat Studio | `/chat/` | Multi-turn AI chat, history sidebar, approval cards, inline dish/restaurant cards, live cart drawer |

### 2. Example Multi-Turn Chat Flows

**Personalized recommendation and confirmed add-to-cart:**

```text
You: Order something special for me
Twiggy Genie: What budget do you have in mind?

You: 400
Twiggy Genie: I recommend Mysore Masala Dosa (Special) from Sweet Corner 85 for ₹341. Would you like me to add it to your cart?

You: Yes, add it.
Twiggy Genie: Added successfully. Your cart total is ₹341.
```

*(Dishes are selected live via MCP according to city, diet, allergens, budget, and ranking—nothing is hardcoded.)*

**Unavailable item & category switching:**

```text
You: Search for veg burger under ₹300.
Twiggy Genie: No matching veg burger was found within ₹300 in Bengaluru — it is not currently available on the menu right now (increasing the budget won't help). Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.

You: biryani
Twiggy Genie: No matching veg Biryani was found within ₹300 in Bengaluru — it is not currently available in Bengaluru (increasing the budget won't help). It is available in Chennai, Hyderabad, Mumbai. Available categories in Bengaluru: Chinese, Desserts, North Indian, South Indian, Street Food.
```

**Supported natural-language cart & order commands:**

- `"Add two Masala Dosa"` — triggers approval gate for `add_to_cart(dish_id=..., quantity=2)`
- `"Show another"` — cycles to the next grounded recommendation
- `"Add this"` / `"That one"` — resolves the pending dish or top recommendation
- `"Show my remaining budget"` — calls live `view_cart` and reports effective/used/remaining budget
- `"Make my cart under ₹200"` — reports overage without silently deleting items
- `"Remove the last item"` — fetches live cart and asks confirmation before removal
- `"Cancel TG-CFBA89D8"` or `"Cancel my order"` — resolves UUID or reference and requests confirmation

### 3. Voice Search

Click the microphone button on `/`, `/restaurants/`, or `/chat/`:
- Uses browser **Web Speech API** (`en-IN`) when available on `http://127.0.0.1:8000` or HTTPS.
- Automatically falls back to **Groq Whisper** (`MediaRecorder` → `POST /api/agent/transcribe`) on Firefox, Brave, or when browser speech recognition throws `network` / `service-not-allowed` / `language-not-supported`. Requires being logged in and a valid `GROQ_API_KEY`.
- Auto-submits search forms on `/` and `/restaurants/`; populates `#chat-input` on `/chat/` for review before sending.

---

## API Documentation

All protected endpoints accept `Authorization: Bearer <JWT>` (and browser session cookies + CSRF where enabled). Trailing slashes are intentionally omitted on commerce, order, agent, and eval endpoints.

### Authentication & Evaluation

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Public | Create user + profile; returns `user`, `profile`, `access`, `refresh` (`201`) |
| `POST` | `/api/auth/login/` | Public | Exchange credentials for `access` and `refresh` JWTs |
| `POST` | `/api/auth/token/refresh/` | Public | Rotate/refresh access JWT |
| `GET` / `PATCH` | `/api/auth/profile/` | Required | Read or update authenticated user's preferences |
| `POST` | `/api/eval/token` | Public (throttled `120/hour`) | Create isolated eval user & profile; returns `201 {"token": "<jwt>"}` |

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

Response (`201 Created`):

```json
{
  "token": "<jwt-access-token>"
}
```

### Restaurants & Menus

| Method | Path | Auth | Query Parameters |
|---|---|---|---|
| `GET` | `/api/restaurants` | Required | `city`, `cuisine`, `query`, `restaurant_name`, `diet`, `exclude_allergens`, `min_rating`, `min_dish_rating`, `max_price`, `max_total`, `quantity`, `min_spice`, `max_spice`, `max_eta_minutes`, `limit`, `cursor` |
| `GET` | `/api/restaurants/<restaurant_id>/menu` | Required | `query`, `diet`, `exclude_allergens`, `min_dish_rating`, `max_price`, `max_total`, `quantity`, `min_spice`, `max_spice`, `max_eta_minutes`, `limit`, `cursor` |

*(Note: `order_budget` is supported on the MCP `search_restaurants` / `get_menu` tools; the REST views above accept `max_price` and `max_total`.)*

### Cart & Flexible Budget

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/cart` | Required | Active cart items, totals, budget summary, ETA, and safety violations |
| `DELETE` | `/api/cart` | Required | Clear active cart (optional `?expected_cart_version=`) |
| `POST` | `/api/cart/items` | Required | Add item `{dish_id, quantity, max_total?, max_eta_minutes?, exclude_allergens?, diet?, expected_cart_version?}` |
| `PATCH` | `/api/cart/items/<dish_id>` | Required | Set exact `quantity` (`0` removes item) |
| `DELETE` | `/api/cart/items/<dish_id>` | Required | Remove item (optional `?expected_cart_version=`) |
| `POST` | `/api/cart/swap` | Required | Atomic swap `{old_dish_id, new_dish_id, quantity?, expected_cart_version?}` |
| `POST` | `/api/cart/constraints` | Required | Tighten `max_total`, `max_eta_minutes`, `exclude_allergens`, or `diet` |
| `PATCH` | `/api/cart/budget` | Required | Set `{"order_budget": 800}` or reset to profile default with `{"order_budget": null}` |

```bash
curl -X PATCH http://127.0.0.1:8000/api/cart/budget \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"order_budget": 800}'
```

### Orders & Live Tracking (SSE)

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/orders/preview` | Required | Validate cart; return `confirmation_id` (or `HIGH_VALUE_CONFIRMATION_REQUIRED` when total `> ₹2,000`) |
| `POST` | `/api/orders/high-value-confirmation` | Required | Acknowledge `{high_value_confirmation_id}`; returns final `confirmation_id` |
| `POST` | `/api/orders/place` | Required | Atomically place order with single-use `{confirmation_id}` (`201`) |
| `GET` | `/api/orders` | Required | List authenticated user's orders (`limit` `1–50`, `offset`) |
| `GET` | `/api/orders/<order_id>` | Required | Order detail (accepts UUID or `TG-XXXXXXXX`) |
| `GET` | `/api/orders/<order_id>/track` | Required | Current status and history (UUID or `TG-XXXXXXXX`) |
| `POST` | `/api/orders/<order_id>/cancel` | Required | Cancel `PLACED` or `ACCEPTED` order (`{reason?}`) |
| `GET` | `/api/orders/stream` | Required (throttled) | Bounded multi-order SSE (`?interval=3` `[1–10]`, `?max_seconds=25` `[1–60]`, `?once=1`) |
| `GET` | `/api/orders/<order_id>/stream` | Required (throttled) | Bounded single-order SSE (`?interval=2` `[1–10]`, `?max_seconds=25` `[1–60]`, `?once=1`) |

### AI Agent, Conversations & Voice Transcription

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/agent/chat` | Required (throttled) | Run one LangGraph turn `{message, conversation_id?}` |
| `POST` | `/api/agent/chat/stream` | Required (throttled) | SSE stream: `status` → `meta` → `tool*` → `token*` → `done` (or `error`) |
| `POST` | `/api/agent/approve` | Required | Deterministically execute or reject `{approval_id, decision}` |
| `POST` | `/api/agent/transcribe` | Required (throttled) | Multipart `audio` upload (`≤ 5 MB`, `.webm/.ogg/.wav/.mp3/.m4a/.mp4/.oga`); returns `{"text": "..."}` |
| `GET` / `DELETE` | `/api/agent/conversations` | Required | List or delete all conversations for current user |
| `GET` / `DELETE` | `/api/agent/conversations/<conversation_id>` | Required | Fetch or delete one conversation |
| `POST` | `/api/agent/conversations/<conversation_id>/clear` | Required | Clear messages, approvals, and grounded context for one conversation |

### Official MCP Tools

Served by `mcp_server/tools.py` (`mcp==2.4.1`, `MCPServer`). Every tool derives identity from the verified JWT `ContextVar` (never from tool arguments) and returns `{"ok": true, "data": ...}` or `{"ok": false, "error": {...}}`.

**Mandatory 8 Tools**

| Tool | Approval Gate? | Arguments |
|---|---|---|
| `search_restaurants` | No | `city?`, `cuisine?`, `query?`, `restaurant_name?`, `diet?`, `exclude_allergens?`, `min_rating?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` |
| `get_menu` | No | `restaurant_id`, `query?`, `diet?`, `exclude_allergens?`, `min_dish_rating?`, `max_price?`, `max_total?`, `order_budget?`, `quantity=1`, `min_spice?`, `max_spice?`, `max_eta_minutes?`, `limit=10`, `cursor?` |
| `add_to_cart` | Yes | `dish_id`, `quantity=1`, `expected_cart_version?` |
| `view_cart` | No | *(none)* |
| `preview_order` | No | *(none)* |
| `place_order` | Yes | `confirmation_id` |
| `track_order` | No | `order_id` *(UUID or `TG-XXXXXXXX`)* |
| `cancel_order` | Yes | `order_id`, `reason=""` *(UUID or `TG-XXXXXXXX`)* |

**Additional 7 Tools**

| Tool | Approval Gate? | Arguments |
|---|---|---|
| `update_cart_item` | Yes | `dish_id`, `quantity`, `expected_cart_version?` (`0` removes) |
| `remove_from_cart` | Yes | `dish_id`, `expected_cart_version?` |
| `swap_cart_item` | Yes | `old_dish_id`, `new_dish_id`, `quantity?`, `expected_cart_version?` |
| `clear_cart` | Yes | `expected_cart_version?` |
| `set_order_budget` | Yes | `order_budget` (`float \| null`), `expected_cart_version?` |
| `confirm_high_value` | Yes | `high_value_confirmation_id` |
| `list_orders` | No | `limit=20`, `offset=0` |

**MCP SDK v2 Streamable HTTP Client Snippet (`httpx2`)**

```python
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async with httpx2.AsyncClient(
    headers={'Authorization': f'Bearer {token}'},
    timeout=httpx2.Timeout(30.0, read=300.0),
) as http_client:
    async with streamable_http_client('http://127.0.0.1:8001/mcp', http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool('search_restaurants', {'diet': 'veg'})
```

---

## Security

### Implemented Measures

- **Fail-fast production secrets:** When `DEBUG=False`, missing `DJANGO_SECRET_KEY`, `django-insecure-` prefixes, or empty `ALLOWED_HOSTS` raise `ImproperlyConfigured`.
- **HTTPS & cookie hardening:** `SESSION_COOKIE_HTTPONLY=True`, `SameSite='Lax'`, `X_FRAME_OPTIONS='DENY'`, `SECURE_CONTENT_TYPE_NOSNIFF=True`, `REFERRER_POLICY='same-origin'`, plus secure cookies, `SECURE_SSL_REDIRECT`, `SECURE_PROXY_SSL_HEADER`, and HSTS (`31536000s`) when `DEBUG=False`.
- **CSRF & open-redirect protection:** Session POSTs enforce CSRF; login `?next=` targets are validated with `url_has_allowed_host_and_scheme`.
- **Log secret redaction:** `SecretRedactingFilter` masks `Bearer ...`, `gsk_*`, passwords, API keys, and confirmation tokens before emission.
- **Prompt-injection containment:** Restaurant descriptions are excluded from API/MCP search payloads; untrusted text entering LLM context is sanitized and enclosed in `<untrusted_data>` tags via `commerce/safety.py`.
- **Fail-closed allergen checks:** Missing or non-list allergen metadata fails closed for allergic users, with conservative dish-name contradiction checks.
- **Token hygiene & isolation:** `OrderConfirmation` stores only SHA-256 hashes (5-min expiry, single-use); `stateless_http=True` + `ContextVar` prevents cross-user MCP session bleed.
- **Static safety scan:** Zero `mark_safe`, `|safe`, `.raw()`, `.extra()`, `eval()`, or `exec()` across app code and templates. Only SQLite `PRAGMA` statements in `db_sqlite.py` invoke `cursor.execute`.

### Known Limitations

- **Password validators disabled:** `AUTH_PASSWORD_VALIDATORS = []` is currently set in `TwiggyGenie/TwiggyGenie/settings.py`. Re-enable Django's default password validators before exposing public user signup in production.
- **Eval endpoint throttle override:** `EvalTokenAPIView` uses `EvalTokenThrottle(AnonRateThrottle)` hardcoded to `120/hour`, rather than the `EVAL_TOKEN_RATE` (`20/min`) entry in `DEFAULT_THROTTLE_RATES`.
- **Per-process rate-limit cache:** `LocMemCache` does not share throttle counters across multiple WSGI worker processes; switch to a shared cache backend (e.g., `DatabaseCache`) for strict cross-worker limits.
- **SQLite concurrency:** WAL mode and `busy_timeout=20000` work well for single-node workloads, but SQLite does not enforce PostgreSQL `SELECT ... FOR UPDATE` row locks.
- **MCP OAuth 2.1:** Bearer JWT authentication supports evaluators and direct clients, not external OAuth 2.1 discovery workflows.
- **Process-local checkpointer:** LangGraph `InMemorySaver` resets on process restart; durable messages and grounded context persist in SQLite (`AgentConversation`, `AgentMessage`, `PendingApproval`).
- **Synthetic dataset:** Contains `0` burgers and `0` pizzas, and `0` open `Biryani` / `Healthy` / `Seafood` restaurants in `Bengaluru` (`Biryani` exists in `Chennai`, `Hyderabad`, and `Mumbai`). Dishes are synthetic and **not** medically certified allergy-free.
- **SSE chat streaming:** Progressively streams the sanitized, verified response after MCP tool execution rather than raw internal LLM reasoning tokens.
- **Hosted deployment limits:** On PythonAnywhere Free accounts, outbound HTTPS to `api.groq.com` may be blocked by the proxy allowlist, and continuous `simulate_orders` daemons require a Paid Always-On task.

---

## Testing

Automated tests run against an isolated in-memory SQLite database with mocked Groq responses—no live API key is required and `db.sqlite3` is never modified. The repository currently contains **91 test methods** across 15 test modules (`accounts`, `ai_agent`, `carts`, `mcp_server`, `orders`, `restaurants`).

### Commands

```powershell
# Django system & migration checks
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
.\venv\Scripts\python.exe TwiggyGenie\manage.py makemigrations --check --dry-run

# Full automated test suite (all 6 apps)
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent

# Targeted suites
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_streaming_and_security -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_recommendation_flow ai_agent.test_food_filtering -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_module13_eval ai_agent.test_module14_bonus -v 2

# JavaScript syntax checks
node --check TwiggyGenie\static\js\app.js
node --check TwiggyGenie\static\js\dashboard.js
node --check TwiggyGenie\static\js\order_tracking.js

# Live HTTP MCP smoke test (requires Terminal 1 & Terminal 2 running)
.\venv\Scripts\python.exe TwiggyGenie\mcp_server\smoke_test.py
```

### Verified Test Results

| Verification Check | Result |
|---|---|
| `manage.py check` *(latest run)* | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` *(latest run)* | `No changes detected` |
| `ai_agent.test_streaming_and_security` *(latest run, includes Whisper transcribe API & mobile layout assertions)* | **6 / 6 passed** (`13.545s`) |
| `node --check app.js` / `dashboard.js` *(latest run)* | Exit code `0` |
| `ai_agent.test_recommendation_flow` + `ai_agent.test_food_filtering` *(verified prior to latest README update)* | **8 / 8 passed** (`19.651s`) |
| Full 6-app suite *(Module 15 baseline, prior to adding 2 latest tests)* | **89 / 89 passed** (`0` failed, `0` errors, `0` skipped) |
| `manage.py check --deploy` (`DEBUG=False`, 55+ char key) | `System check identified no issues (0 silenced).` |
| `manage.py collectstatic --dry-run --noinput` | `162 static files copied` |

*(Re-run the full 6-app test command after any modification to verify all 91 test methods end to end.)*

---

## Deployment

PythonAnywhere runs Django over **WSGI** without arbitrary inbound ports (such as `8001`). Twiggy Genie supports PythonAnywhere natively via **`MCP_TRANSPORT=inprocess`** and **SQLite**.

### PythonAnywhere Manual Deployment

1. **Create Web App:** Web tab → **Add a new web app** → **Manual configuration** → **Python 3.12+**.
2. **Clone repository & create virtualenv:**
   ```bash
   cd ~
   git clone https://github.com/Kamran0018/Twiggy-Genie.git TwiggyGenie
   mkvirtualenv --python=/usr/bin/python3.12 twiggy
   workon twiggy
   cd ~/TwiggyGenie && pip install --upgrade pip && pip install -r requirements.txt
   ```
   Set the Web tab Virtualenv path to `/home/<username>/.virtualenvs/twiggy`.
3. **Create `/home/<username>/TwiggyGenie/.env`** based on `.env.example` with `DEBUG=False`, a generated 50+ character `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS=<username>.pythonanywhere.com`, `CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com`, `GROQ_API_KEY`, and `MCP_TRANSPORT=inprocess`.
4. **Initialize database & static assets:**
   ```bash
   cd ~/TwiggyGenie/TwiggyGenie
   workon twiggy
   python manage.py check --deploy
   python manage.py migrate
   python manage.py import_dataset
   python manage.py collectstatic --noinput
   ```
5. **Map static files in the Web tab:**
   - `/static/` → `/home/<username>/TwiggyGenie/TwiggyGenie/staticfiles`
   - `/media/` → `/home/<username>/TwiggyGenie/TwiggyGenie/media` *(optional)*
6. **Configure the WSGI file** (replace `<username>` with your PythonAnywhere username):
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
9. **Optional background tasks:** Schedule daily `backup_sqlite`, and run `simulate_orders --once` (Scheduled Task on Free plans) or `simulate_orders --interval 3` (Always-On Task on Paid plans).

### SQLite Online Backup & Restore

Never copy a live WAL-mode SQLite file using raw `cp` or `shutil.copy`. Use the built-in management commands:

```powershell
# Create verified online backup + SHA-256 checksum inside backups/
.\venv\Scripts\python.exe TwiggyGenie\manage.py backup_sqlite

# Restore (creates a pre-restore safety snapshot and runs PRAGMA integrity_check)
.\venv\Scripts\python.exe TwiggyGenie\manage.py restore_sqlite TwiggyGenie\backups\db-<timestamp>.sqlite3 --yes
```

---

## Future Improvements

The following capabilities are **not yet implemented** and represent realistic next steps:

- Re-enable Django `AUTH_PASSWORD_VALIDATORS` in production settings and wire `EVAL_TOKEN_RATE` directly into `EvalTokenThrottle`.
- Replace `LocMemCache` with a shared backend (e.g., `DatabaseCache` or Redis) for cross-worker rate limiting.
- Add PostgreSQL / managed DB deployment profile with full `SELECT ... FOR UPDATE` row-locking and ASGI hosting for horizontal SSE scaling.
- Swap LangGraph `InMemorySaver` for a persistent database checkpointer so graph checkpoints survive worker restarts identically to `AgentConversation`.
- Add OAuth 2.1 discovery support on top of Bearer JWT authentication for broader external MCP client compatibility.
- Capture genuine desktop/mobile screenshots and a demo GIF under `assets/screenshots/`, and add automated Playwright visual regression checks.
- Clean up the duplicate nested `TwiggyGenie/.git` directory before adding CI workflows (GitHub Actions running `manage.py check`, tests, and `node --check`).

---

## Contributing

Contributions, bug reports, and documentation improvements are welcome:

1. Fork the repository and create a feature branch (`git checkout -b feat/your-feature`).
2. Follow the existing service-layer separation—keep commerce/safety rules inside `commerce/`, `carts/`, and `orders/`, and expose mutations to the agent exclusively through MCP tools.
3. Never commit `.env` files, API keys, `db.sqlite3`, or changes to `dataset/`.
4. Add or update automated tests covering your change and ensure checks pass:
   - `manage.py check`
   - `manage.py makemigrations --check --dry-run`
   - `manage.py test accounts restaurants carts orders mcp_server ai_agent`
   - `node --check` for any modified JS files
5. Open a pull request describing the motivation, changes made, and actual test output.

---

## License

This repository currently has **no specified license** (no `LICENSE` file is present). Until a license is added, standard default copyright rules apply—please contact the author before redistributing or using this code commercially.

---

## Author

**Md Kamran Ansari**

- **LinkedIn:** [linkedin.com/in/kamran-ansari01](https://www.linkedin.com/in/kamran-ansari01/)
- **GitHub:** [github.com/Kamran0018](https://github.com/Kamran0018)
- **Email:** [mdkamran7506@gmail.com](mailto:mdkamran7506@gmail.com)
