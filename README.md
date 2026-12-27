# Twiggy Genie

AI-powered food ordering platform built with Django, Django REST Framework, SimpleJWT, the official Python MCP SDK (`mcp==2.4.1`), LangGraph (`1.3.6`), Groq (`langchain-groq==1.2.1`), and SQLite (with PostgreSQL compatibility via `DATABASE_URL`).

## Module Progress

- [x] **Module 01:** Basic Django project setup, `.env`, `.gitignore`, templates, static files, homepage, SQLite default
- [x] **Module 02:** Custom `User` model, `UserProfile`, session auth pages, JWT API, mandatory `POST /api/eval/token` endpoint
- [x] **Module 03:** `restaurants` app (`Restaurant` and `Dish` models), idempotent `import_dataset` command, Django Admin, restaurant list & menu pages
- [x] **Module 04:** Shared `commerce/` service layer (diet/allergen policy, Haversine ETA, search & menu services), `GET /api/restaurants` & `GET /api/restaurants/<restaurant_id>/menu` APIs
- [x] **Module 05:** `carts` app (`Cart` and `CartItem` models), deterministic safety guardrails, cart REST APIs, cart UI & Add to Cart buttons
- [x] **Budget Enhancement:** Editable profile default budget + optional order-specific budget (`PATCH /api/cart/budget`)
- [x] **Module 06:** `orders` app (`Order`, `OrderItem`, `OrderConfirmation`, `OrderStatusEvent`), two-stage high-value confirmation (`> ₹2,000`), lifecycle simulator (`simulate_orders`), cancellation, tracking, history, and UI
- [x] **Module 07:** Official MCP Python SDK (`mcp 2.4.1` `MCPServer`) over Streamable HTTP at `http://127.0.0.1:8001/mcp` with JWT Bearer authentication and 15 typed tools
- [x] **Module 08:** `ai_agent` app with LangGraph `StateGraph`, Groq `ChatGroq` (`openai/gpt-oss-20b`), official MCP Streamable HTTP client, deterministic approval gate, and `POST /api/agent/chat` + `POST /api/agent/approve`
- [x] **Module 09:** Persistent multi-turn conversation memory (`AgentConversation.title`, `last_context` with grounded MCP IDs, history window capped at 10 turns) and conversation CRUD APIs (`GET /api/agent/conversations`, `GET/DELETE /api/agent/conversations/<conversation_id>`)
- [x] **Module 10:** ChatGPT-style responsive Genie Chat Dashboard at `/chat/` with conversation sidebar, chat bubbles, approval UI, and live cart panel (green accent theme)
- [ ] **Module 11+:** Pending approval

## AI Agent (Module 08)

- **Environment variables:**
  - `GROQ_API_KEY=`
  - `GROQ_MODEL=openai/gpt-oss-20b`
  - `MCP_SERVER_URL=http://127.0.0.1:8001/mcp`
- **Graph nodes:** `receive_message` → `understand_intent` → `decide_action` → (`call_mcp_tool` → `validate_tool_result` → `generate_response` | `check_pending_approval` | `handle_error`)
- **Approval gate:** Read-only tools execute automatically. Mutating tools (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`, `set_order_budget`, `confirm_high_value`, `place_order`, `cancel_order`) ALWAYS create a server-side `PendingApproval` and require explicit `POST /api/agent/approve`.
- **API Endpoints:**
  - `POST /api/agent/chat` — `{"conversation_id": "<optional-uuid>", "message": "..."}`
  - `POST /api/agent/approve` — `{"approval_id": "<uuid>", "decision": "approve" | "reject"}`

## Startup Commands (Windows PowerShell)

```powershell
# Terminal 1 — Django API & web server
.\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 8000

# Terminal 2 — Official MCP server
.\venv\Scripts\python.exe -m uvicorn mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

# Terminal 3 — Order simulator (optional)
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders
```

## Automated Tests

```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py test accounts restaurants carts orders mcp_server ai_agent
```
