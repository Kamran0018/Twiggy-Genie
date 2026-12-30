**Repository :** https://github.com/Kamran0018/Twiggy-Genie

# Twiggy Genie: Safe AI Food Ordering Assistant

> Order food in plain English or Hinglish with voice or text. Powered by **Django**, **LangGraph**, **Groq** (`openai/gpt-oss-20b`), and the **Official MCP Python SDK v2** (`mcp==2.4.1`) on **SQLite**.

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/)
[![Django 6.1.4](https://img.shields.io/badge/framework-Django-green.svg)](https://www.djangoproject.com/)
[![LangGraph 1.3.6](https://img.shields.io/badge/orchestration-LangGraph-purple.svg)](https://github.com/langchain-ai/langgraph)
[![MCP SDK v2](https://img.shields.io/badge/protocol-MCP%20v2-black.svg)](https://modelcontextprotocol.io/)
[![SQLite WAL](https://img.shields.io/badge/database-SQLite-003B57.svg)](https://www.sqlite.org/)
[![License: Not Specified](https://img.shields.io/badge/License-Not%20Specified-lightgrey.svg)](#-license)

---

## 🌟 Overview & Capabilities

Twiggy Genie is a full-stack AI food ordering platform where users browse restaurants, filter menus, manage carts, confirm orders, and track deliveries live—without ever letting the LLM touch the database directly or bypass safety rules.

- **Deterministic Diet & Allergen Guardrails:** Enforces `veg`, `jain`, `eggetarian`, and `nonveg` rules plus 7 canonical allergens (`peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`). Unknown allergen metadata fails closed for allergic users.
- **Official MCP Server (15 Tools):** Exposes 8 mandatory + 7 extended tools over Streamable HTTP (`/mcp`, port `8001`) locally and `MCP_TRANSPORT=inprocess` on PythonAnywhere WSGI.
- **LangGraph + Groq Agent:** 8-node `StateGraph` with persistent multi-turn memory (`AgentConversation`, `AgentMessage`, `PendingApproval`), grounded ID resolution, and honest zero-result explanations (`search_meta`).
- **Flexible Order Budget:** Saved default profile budget plus an optional per-order budget (`PATCH /api/cart/budget`) that never modifies your profile or silently deletes cart items.
- **Responsive Light/Dark + Mobile UI:** 3-column Crimson Rose `/chat/` dashboard with live cart/budget meter, SSE streaming, phone bottom nav bar, hamburger menu, and edge-to-edge `100dvh` mobile chat.
- **Dual-Engine Voice Search:** Browser Web Speech API (`en-IN`) with automatic **Groq Whisper** (`whisper-large-v3-turbo`) fallback via `POST /api/agent/transcribe`.
- **Live SSE Order Tracking:** Animated stepper and ETA countdown backed by real SQLite transitions from `manage.py simulate_orders`.
- **Seeded Dataset:** `120` restaurants (`9` closed), `3,000` dishes, `6` cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), `8` cuisines, and `40` eval intents.

---

## 🏗️ Architecture & Pipeline Flow

Every chat turn runs through a compiled LangGraph `StateGraph` and reaches the database exclusively through JWT-authenticated MCP tools:

```text
                  ┌────────────────────────┐
                  │  User (Text / Voice)   │
                  └───────────┬────────────┘
                              │
                              ▼
                  ┌────────────────────────┐
                  │   Django + SSE API     │
                  │  (/api/agent/chat/     │
                  │   stream & transcribe) │
                  └───────────┬────────────┘
                              │
                              ▼
                  ┌────────────────────────┐
                  │  LangGraph StateGraph  │
                  │ (Memory + Groq LLM +   │
                  │  Grounded Context)     │
                  └───────────┬────────────┘
                              │
                              ▼
                  ┌────────────────────────┐
                  │  Official MCP Server   │
                  │  (15 Tools, JWT Auth,  │
                  │   http or inprocess)   │
                  └───────────┬────────────┘
                              │
                  Mutating Action?
                    /          \
                  Yes           No
                  /              \
                 ▼                ▼
    ┌─────────────────────┐   ┌─────────────────────┐
    │   PendingApproval   │   │  Shared Services    │
    │ (Explicit Approve   │   │  (commerce, carts,  │
    │  / Decline Gate)    │   │   orders -> SQLite) │
    └──────────┬──────────┘   └──────────┬──────────┘
               │ (After Approve)         │
               └────────────┬────────────┘
                            ▼
                 ┌─────────────────────┐
                 │  Synced UI Cards +  │
                 │  Live Cart & Track  │
                 └─────────────────────┘
```

**Order Lifecycle (`manage.py simulate_orders`):**
`PLACED (0s)` → `ACCEPTED (+10s)` → `PREPARING (+25s)` → `OUT_FOR_DELIVERY (+50s)` → `DELIVERED (+80s)` *(cancel allowed in `PLACED` / `ACCEPTED`)*

---

## 🛡️ Security Architecture

| Defense Layer | Mechanism | Details |
|---|---|---|
| **Production Secrets** | Fail-fast `settings.py` | Raises `ImproperlyConfigured` when `DEBUG=False` if `DJANGO_SECRET_KEY` is missing, starts with `django-insecure-`, or `ALLOWED_HOSTS` is empty. |
| **Prompt-Injection Guard** | Strip + Delimiter Wrap | Untrusted restaurant `description` fields are excluded from API/MCP search payloads; LLM context is wrapped in `<untrusted_data>` tags via `commerce/safety.py`. |
| **Approval & High-Value Gate** | Server-side Tokens | All 9 mutating MCP tools pause behind `PendingApproval`. Orders `> ₹2,000` require a two-stage, single-use, SHA-256 hashed `OrderConfirmation` (5-min expiry). |
| **Diet, Allergen & Budget** | Deterministic Services | Profile policies can only be tightened, never weakened. Unknown allergen metadata fails closed. `Decimal` math enforced end to end. |
| **MCP User Isolation** | `stateless_http=True` | `BearerAuthMCPApp` verifies JWT per request and stores user identity in a `ContextVar`. No tool accepts `user_id`. |
| **Web & Log Hardening** | Django + Redaction | CSRF on session POSTs, `url_has_allowed_host_and_scheme` login redirects, `SecretRedactingFilter`, `ScopedRateThrottle` (`30/min` chat & SSE), HTTPS/HSTS/secure cookies in prod. |
| **SQLite Integrity** | `db_sqlite.py` | `WAL` mode, `synchronous=NORMAL`, `busy_timeout=20000`, `foreign_keys=ON`. Zero `mark_safe`, `|safe`, `.raw()`, `.extra()`, `eval()`, or `exec()` (only `PRAGMA` via `cursor.execute`). |

---

## ⚙️ Environment Variables

Copy `.env.example` to `.env` (loaded from repo root or `TwiggyGenie/.env`):

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | *(empty)* | Required for live AI chat and Whisper voice fallback. |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | ChatGroq model identifier. |
| `GROQ_WHISPER_MODEL` | `whisper-large-v3-turbo` | Optional env var for `POST /api/agent/transcribe`. |
| `DJANGO_SECRET_KEY` | dev placeholder | Required strong key when `DEBUG=False`. |
| `DEBUG` | `True` | Set `False` in production. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated allowed hosts. |
| `CSRF_TRUSTED_ORIGINS` | *(empty)* | Comma-separated HTTPS origins. |
| `MCP_TRANSPORT` | `http` | `http` (local `:8001/mcp`) or `inprocess` (PythonAnywhere WSGI). |
| `MCP_SERVER_URL` | `http://127.0.0.1:8001/mcp` | Streamable HTTP MCP URL. |
| `SQLITE_DB_PATH` | `TwiggyGenie/db.sqlite3` | Optional SQLite file path override. |
| `SQLITE_BUSY_TIMEOUT_SECONDS` | `20` | SQLite busy wait timeout. |
| `AGENT_CHAT_RATE` / `SSE_STREAM_RATE` | `30/min` / `30/min` | Active DRF `ScopedRateThrottle` limits. |
| `EVAL_TOKEN_RATE` | `20/min` | Configured in settings; `EvalTokenAPIView` currently uses `120/hour`. |
| `ACCESS_TOKEN_LIFETIME_MINUTES` | `30` | SimpleJWT access token TTL (`REFRESH_TOKEN_LIFETIME_DAYS=1`). |
| `EVAL_ACCESS_TOKEN_LIFETIME_SECONDS` | `7200` | JWT TTL for `/api/eval/token`. |
| `LOG_LEVEL` | `INFO` | Root console logger level. |

---

## 🚀 Local Quickstart

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/Kamran0018/Twiggy-Genie.git TwiggyGenie
cd TwiggyGenie

python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux/macOS:
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure `.env`
Copy `.env.example` to `.env` and fill in your values (for local HTTP development):
```ini
DEBUG=True
DJANGO_SECRET_KEY=replace-with-a-generated-50-char-secret-key
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-20b
MCP_TRANSPORT=http
MCP_SERVER_URL=http://127.0.0.1:8001/mcp
```

### 3. Migrate & Seed the Dataset
```bash
python TwiggyGenie/manage.py migrate
python TwiggyGenie/manage.py import_dataset --dry-run
python TwiggyGenie/manage.py import_dataset
python TwiggyGenie/manage.py check
```

### 4. Run Locally (3 Terminals)
```bash
# Terminal 1 — Django Web & REST API (http://127.0.0.1:8000)
python TwiggyGenie/manage.py runserver 127.0.0.1:8000

# Terminal 2 — Official MCP Server (http://127.0.0.1:8001/mcp)
uvicorn mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

# Terminal 3 — Simulated Order Status Updates
python TwiggyGenie/manage.py simulate_orders --interval 3
```
*(Single-process shortcut: set `MCP_TRANSPORT=inprocess` in `.env` and skip Terminal 2.)*

---

## 🔌 API & MCP Tools Summary

| Group | Endpoints |
|---|---|
| **Auth & Eval** | `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/token/refresh/`, `GET`/`PATCH /api/auth/profile/`, `POST /api/eval/token` (`201 {"token": "..."}`) |
| **Catalogue** | `GET /api/restaurants`, `GET /api/restaurants/<restaurant_id>/menu` |
| **Cart & Budget** | `GET`/`DELETE /api/cart`, `POST /api/cart/items`, `PATCH`/`DELETE /api/cart/items/<dish_id>`, `POST /api/cart/swap`, `POST /api/cart/constraints`, `PATCH /api/cart/budget` |
| **Orders & SSE** | `POST /api/orders/preview`, `POST /api/orders/high-value-confirmation`, `POST /api/orders/place`, `GET /api/orders`, `GET /api/orders/<id>`, `GET /api/orders/<id>/track`, `POST /api/orders/<id>/cancel`, `GET /api/orders/stream` (`interval=3`, `max_seconds=25`), `GET /api/orders/<id>/stream` (`interval=2`, `max_seconds=25`) |
| **Agent & Voice** | `POST /api/agent/chat`, `POST /api/agent/chat/stream`, `POST /api/agent/approve`, `POST /api/agent/transcribe` (≤ 5 MB audio), `GET`/`DELETE /api/agent/conversations`, `GET`/`DELETE /api/agent/conversations/<id>`, `POST /api/agent/conversations/<id>/clear` |

**Official MCP Tools (15):**
- *Read-only (6):* `search_restaurants`, `get_menu`, `view_cart`, `preview_order`, `track_order`, `list_orders`
- *Approval-gated (9):* `add_to_cart`, `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`, `set_order_budget`, `confirm_high_value`, `place_order`, `cancel_order`

---

## 💬 Example Chat & Voice Usage

```text
You: Order something special for me
Twiggy Genie: What budget do you have in mind?

You: 400
Twiggy Genie: I recommend Mysore Masala Dosa (Special) from Sweet Corner 85 for ₹341. Would you like me to add it to your cart?

You: Yes, add it.
Twiggy Genie: Added successfully. Your cart total is ₹341.
```

- **Also try:** `"Veg restaurants dikhao"`, `"Add two Masala Dosa"`, `"Show another"`, `"Make my cart under ₹200"`, `"Remove the last item"`, `"Cancel TG-CFBA89D8"`.
- **Voice input:** Click the mic button on `/`, `/restaurants/`, or `/chat/`. Falls back automatically to Groq Whisper when Web Speech API is blocked or unavailable (requires login + `GROQ_API_KEY`).

---

## 🧪 Running Automated Tests

All tests run on an isolated in-memory SQLite database with mocked Groq calls (**91 test methods** across 15 files; zero production DB edits):

```bash
python TwiggyGenie/manage.py check
python TwiggyGenie/manage.py makemigrations --check --dry-run
python TwiggyGenie/manage.py test accounts restaurants carts orders mcp_server ai_agent
node --check TwiggyGenie/static/js/app.js
node --check TwiggyGenie/static/js/dashboard.js
node --check TwiggyGenie/static/js/order_tracking.js
```

**Verified Results:**
- `manage.py check` → `System check identified no issues (0 silenced).`
- `makemigrations --check --dry-run` → `No changes detected`
- `ai_agent.test_streaming_and_security` → **6 / 6 passed** (`13.545s`, includes Whisper transcribe API & mobile template assertions)
- `ai_agent.test_recommendation_flow` + `ai_agent.test_food_filtering` → **8 / 8 passed** (`19.651s`)
- Full 6-app suite *(Module 15 baseline, prior to latest 2 tests)* → **89 / 89 passed** (`0` failed, `0` errors, `0` skipped)

---

## 🚢 PythonAnywhere Deployment

Twiggy Genie runs natively on PythonAnywhere WSGI using **`MCP_TRANSPORT=inprocess`** and **SQLite** (no port `8001` required):

1. Clone repo, create Python `3.12+` virtualenv, and `pip install -r requirements.txt`.
2. Create `~/TwiggyGenie/.env` with `DEBUG=False`, a strong `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS=<user>.pythonanywhere.com`, `CSRF_TRUSTED_ORIGINS=https://<user>.pythonanywhere.com`, `GROQ_API_KEY`, and `MCP_TRANSPORT=inprocess`.
3. Run `python manage.py check --deploy`, `migrate`, `import_dataset`, and `collectstatic --noinput` from `~/TwiggyGenie/TwiggyGenie`.
4. Map `/static/` → `/home/<user>/TwiggyGenie/TwiggyGenie/staticfiles`, enable **Force HTTPS**, paste the WSGI config pointing `PROJECT_ROOT` to `/home/<user>/TwiggyGenie/TwiggyGenie`, and reload.
5. **SQLite Backups:** Always use online backups instead of raw file copies:
   ```bash
   python TwiggyGenie/manage.py backup_sqlite
   python TwiggyGenie/manage.py restore_sqlite TwiggyGenie/backups/db-<timestamp>.sqlite3 --yes
   ```

---

## 📁 Project Structure

```text
TwiggyGenie/
├── dataset/            # 120 restaurants, 3,000 dishes, 40 eval intents
├── TwiggyGenie/        # Inner Django root (manage.py, restaurants_data.json fixture)
│   ├── accounts/       # Custom User, UserProfile, JWT, /api/eval/token
│   ├── ai_agent/       # LangGraph, Groq, MCP transport, memory, SSE, Whisper
│   ├── carts/          # Cart, CartItem, guardrails, flexible budget
│   ├── commerce/       # Shared catalogue, diet/allergen policy, ETA, safety
│   ├── mcp_server/     # Official MCPServer (15 tools), BearerAuthMCPApp
│   ├── orders/         # Orders, confirmations, simulator, live SSE, backup/restore
│   ├── restaurants/    # Restaurant, Dish, import_dataset, search/menu APIs
│   ├── static/         # style.css, dashboard.css/js, app.js, order_tracking.js
│   ├── templates/      # Responsive desktop & mobile Django templates
│   └── TwiggyGenie/    # settings.py, urls.py, wsgi.py, asgi.py, db_sqlite.py, logging_utils.py
├── .env.example
├── requirements.txt
└── README.md
```

---

## ⚠️ Limitations & Notes

- **Password validators:** `AUTH_PASSWORD_VALIDATORS = []` is currently set in `TwiggyGenie/TwiggyGenie/settings.py`; re-enable Django validators before public signup.
- **Throttling & caching:** `EvalTokenAPIView` uses a hardcoded `120/hour` throttle instead of `EVAL_TOKEN_RATE`, and `LocMemCache` is per-process (use `DatabaseCache` for strict multi-worker limits).
- **Dataset coverage:** Contains `0` burgers/pizzas and `0` open `Biryani`/`Healthy`/`Seafood` spots in Bengaluru (`Biryani` is in Chennai, Hyderabad, and Mumbai). Dishes are synthetic, not medically certified allergy-free.
- **SQLite & Hosting:** SQLite WAL handles single-node traffic without Postgres row locks; PythonAnywhere Free accounts may restrict outbound `api.groq.com` and require Paid Always-On tasks for continuous `simulate_orders`.
- **Auth / Checkpointer:** MCP uses Bearer JWT (not OAuth 2.1); LangGraph `InMemorySaver` is process-local while durable history persists in SQLite.
- **Screenshots:** No screenshots or demo GIFs are currently committed in the repo.

---

## 📄 License

This project currently has **no specified license** (no `LICENSE` file is present). Contact the author before redistributing or using commercially.

---

## 👤 Author

**Md Kamran Ansari** · [LinkedIn](https://www.linkedin.com/in/kamran-ansari01/) · [GitHub](https://github.com/Kamran0018) · [mdkamran7506@gmail.com](mailto:mdkamran7506@gmail.com)
