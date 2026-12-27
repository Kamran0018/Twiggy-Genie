# Architecture Overview

## Layered System Design
Twiggy Genie enforces a strict separation between **presentation**, **AI orchestration**, **tool protocol**, and **deterministic business logic** so that LLMs never bypass validation or safety rules.

```text
┌──────────────────────────────────────────────────────────┐
│ Frontend: Django Templates + CSS + Vanilla JS            │
│  • /chat/ (dashboard.js: SSE ReadableStream + approvals) │
│  • /orders/ & /orders/<id>/ (order_tracking.js: SSE)     │
│  • /restaurants/, /cart/, /accounts/                     │
└───────────────┬──────────────────────────────────────────┘
                │ Session+CSRF or JWT Bearer
                ▼
┌──────────────────────────────────────────────────────────┐
│ Django Project (TwiggyGenie/TwiggyGenie)                 │
│  • REST APIs (accounts, restaurants, carts, orders)      │
│  • SSE Endpoints (chat/stream, orders/stream)            │
│  • Security: ScopedRateThrottle, SecretRedactingFilter,  │
│    safe JSON/HTML error handlers, open-redirect check    │
└───────────────┬──────────────────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────┐
│ LangGraph Agent (ai_agent)                               │
│  StateGraph: receive_message → understand_intent →       │
│  decide_action → call_mcp_tool → validate_tool_result →  │
│  check_pending_approval / generate_response / handle_err │
│  • Groq ChatGroq (openai/gpt-oss-20b) structured output  │
│  • InMemorySaver checkpointer + SQLite AgentConversation │
│  • Short-lived internal JWT (never sent to LLM or state) │
└───────────────┬──────────────────────────────────────────┘
                │ MCP_TRANSPORT=http (local :8001/mcp)
                │ MCP_TRANSPORT=inprocess (PythonAnywhere WSGI)
                ▼
┌──────────────────────────────────────────────────────────┐
│ Official MCP Server (mcp_server, mcp==2.4.1 MCPServer)   │
│  • Stateless per-request JWT Bearer auth (ContextVar)    │
│  • 15 typed tools (8 mandatory + 7 additional)           │
└───────────────┬──────────────────────────────────────────┘
                │ sync_to_async
                ▼
┌──────────────────────────────────────────────────────────┐
│ Shared Deterministic Commerce Services                   │
│  • commerce/ (catalogue, diet/allergen policy, ETA,      │
│    safety/untrusted-data sanitization)                   │
│  • carts/ (guardrails, single-restaurant, cart version,  │
│    flexible order budget)                                │
│  • orders/ (single-use hashed tokens, high-value >₹2000  │
│    challenge, immutable snapshots, simulator)            │
└───────────────┬──────────────────────────────────────────┘
                │ Django ORM (zero raw SQL)
                ▼
┌──────────────────────────────────────────────────────────┐
│ SQLite Database (db.sqlite3)                             │
│  WAL mode · busy_timeout=20000 · foreign_keys=ON         │
└──────────────────────────────────────────────────────────┘
```

## Key Safety Boundaries
1. **Untrusted Data:** Restaurant descriptions (which intentionally contain prompt injections in the dataset) are stripped from API/MCP search payloads and LLM context is wrapped in `<untrusted_data>` delimiters via `commerce/safety.py`.
2. **Policy Non-Weakening:** `commerce/policy.py` intersects user profile diet with requested diet and unions profile allergens with extra exclusions. Unknown/non-list allergen metadata fails closed for allergic users.
3. **Human Approval Gate:** All mutating MCP tools (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart`, `set_order_budget`, `confirm_high_value`, `place_order`, `cancel_order`) pause behind a server-side `PendingApproval` row outside the LLM loop.
4. **High-Value Orders (`> ₹2,000`):** Two-stage cryptographic token challenge (`HIGH_VALUE_CONFIRMATION` → `FINAL`), each single-use, hashed with SHA-256, and invalidated if cart/budget/profile changes.
5. **User Isolation:** Every query, conversation, cart, order, SSE stream, and MCP call derives user identity solely from the verified session or JWT Bearer token (`user_id` arguments from LLMs are stripped by `tool_adapter.py`).

## Dual MCP Transport (Local vs PythonAnywhere)
- **Local (`MCP_TRANSPORT=http`):** Uses the official MCP SDK v2 `streamable_http_client` with `httpx2.AsyncClient` against `uvicorn mcp_server.asgi:app` on port `8001`.
- **PythonAnywhere WSGI (`MCP_TRANSPORT=inprocess`):** Uses `ai_agent/mcp_transport.py` to authenticate the JWT via `mcp_server.auth.authenticate_bearer_token`, bind `ContextVar`, and call the exact same official `mcp_server.tools.mcp` tool dispatcher in-process—no inbound port required.
