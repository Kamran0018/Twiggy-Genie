# Testing Guide

All automated tests run on an **isolated in-memory SQLite database** (`Django` `TestCase` / `TransactionTestCase`) with **no real Groq API key required** and **no mutations to production `db.sqlite3`**.

## Commands

```powershell
# Django system check
.\venv\Scripts\python.exe TwiggyGenie\manage.py check

# Migration consistency check
.\venv\Scripts\python.exe TwiggyGenie\manage.py makemigrations --check --dry-run

# Complete automated test suite (all 6 apps)
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent

# Individual suites
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts
.\venv\Scripts\python.exe TwiggyGenie\manage.py test restaurants
.\venv\Scripts\python.exe TwiggyGenie\manage.py test carts
.\venv\Scripts\python.exe TwiggyGenie\manage.py test orders
.\venv\Scripts\python.exe TwiggyGenie\manage.py test mcp_server
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_module13_eval -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_module14_bonus -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_streaming_and_security -v 2
.\venv\Scripts\python.exe TwiggyGenie\manage.py test ai_agent.test_food_filtering -v 2
```

## JavaScript Syntax Checks
```powershell
node --check TwiggyGenie\static\js\dashboard.js
node --check TwiggyGenie\static\js\order_tracking.js
```

## Live Streamable HTTP MCP Smoke Test
Requires Terminal 1 (`runserver 127.0.0.1:8000`) and Terminal 2 (`uvicorn mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001`) running first:
```powershell
.\venv\Scripts\python.exe TwiggyGenie\mcp_server\smoke_test.py
```

## Production Deployment Check
```powershell
$env:DEBUG='False'
$env:DJANGO_SECRET_KEY='<strong-50+-char-random-key>'
$env:ALLOWED_HOSTS='yourusername.pythonanywhere.com'
$env:CSRF_TRUSTED_ORIGINS='https://yourusername.pythonanywhere.com'
.\venv\Scripts\python.exe TwiggyGenie\manage.py check --deploy
```

## Test Coverage Summary
- `accounts/tests.py` — Session auth, signup/login/logout, JWT APIs, profile isolation, `POST /api/eval/token`.
- `restaurants/tests.py` & `test_search_api.py` — Dataset import idempotency, dry-run, rollback, ETA, dietary/allergen policies, cross-city search.
- `carts/tests.py` & `test_budget.py` — Guardrails, single-restaurant, max quantity, versioning, flexible order budget.
- `orders/tests.py` — Confirmations, high-value `> ₹2,000`, simulator idempotency, cancellation, UUID + `order_reference` lookup.
- `mcp_server/tests.py` — Tool registration, bearer auth, full lifecycle guardrails.
- `ai_agent/tests.py`, `test_memory.py`, `test_e2e_audit.py`, `test_recommendation_flow.py`, `test_food_filtering.py` — LangGraph routing, multi-turn memory, special order dialogue, burger/pizza filtering against real dataset JSON, cart/order shortcuts, error handling.
- `ai_agent/test_streaming_and_security.py` — SSE chat streaming, live order SSE tracking + simulator progression, `inprocess` MCP auth, CSRF, open-redirect block, prompt-injection sanitization, secret-redacting log filter, SQLite online backup/restore integrity round-trip.
- `ai_agent/test_module13_eval.py` — All 4 eval diets + validation errors, all 8 mandatory tools through `MCPServer` protocol, missing-allergen fail-closed, expired/reused/cross-user tokens, offline mocked Groq run.
- `ai_agent/test_module14_bonus.py` — Per-dish reasons, enriched dish cards, `"Add two Masala Dosa"`, `"Remove the last item"`, `"Show my remaining budget"`, `"Make my cart under ₹200"`, `"show another"`, `"add this"`, and complete 8-step MCP user journey.
