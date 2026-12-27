# Known Limitations

1. **Dataset coverage:**
   - The supplied dataset contains 120 restaurants (9 closed) and 3,000 dishes across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`) and 8 cuisines (`Biryani`, `Chinese`, `Desserts`, `Healthy`, `North Indian`, `Seafood`, `South Indian`, `Street Food`).
   - There are **0 burgers** and **0 pizzas** in the dataset, and **0 open Biryani / Healthy / Seafood restaurants in Bengaluru** (`Biryani` exists in `Chennai`, `Hyderabad`, and `Mumbai`). The agent reports this honestly instead of substituting unrelated food.
   - Synthetic dish allergen metadata is enforced deterministically with conservative name-contradiction checks, but dataset dishes are **not** medically certified allergy-free.
2. **SQLite concurrency:**
   - WAL mode and `busy_timeout=20s` handle single-node traffic well, but SQLite does not enforce PostgreSQL-style `SELECT ... FOR UPDATE` row-level locks and is not designed for multi-server horizontal scaling.
3. **PythonAnywhere hosting limits:**
   - **WSGI only:** No ASGI, WebSockets, or inbound port `8001` MCP HTTP listener — use `MCP_TRANSPORT=inprocess`.
   - **Free-plan outbound allowlist:** `api.groq.com` connectivity must be verified manually (may require a Paid plan).
   - **Background simulator:** Free plans lack persistent Always-On tasks; use Scheduled Tasks (`simulate_orders --once`) on Free or Always-On tasks (`simulate_orders --interval 3`) on Paid.
   - **SSE worker contention:** Streaming chat (`POST /api/agent/chat/stream`) and bounded order tracking (`GET /api/orders/<id>/stream?max_seconds=25`) hold a WSGI worker during each finite stream. On 1–2 worker Free plans, multiple simultaneous tracking tabs serialize.
4. **AI chat streaming granularity:**
   - LangGraph uses Groq `with_structured_output(PlannedAction)` to avoid hallucinated IDs and keep internal reasoning private. SSE `token` events stream the verified, sanitized response progressively after MCP execution rather than raw freeform LLM chain-of-thought.
5. **Rate-limiting cache:**
   - `CACHES` uses `LocMemCache` (per-process). For strict global throttling across multiple WSGI workers, configure a shared cache backend (e.g., Django's `DatabaseCache`).
6. **External OAuth compatibility:**
   - The MCP server authenticates via `Authorization: Bearer <JWT>`. That satisfies evaluator tokens (`POST /api/eval/token`) and direct clients, though external AI clients requiring full OAuth 2.1 discovery flows are not implemented.
7. **Live verification vs mocked LLM tests:**
   - Automated tests mock the Groq planner (so CI needs no real API key) and test all 8 mandatory tools through the official `MCPServer` protocol in-process; the HTTP wire `mcp_server/smoke_test.py` requires running Django (`8000`) and MCP (`8001`) locally.
8. **Process-local LangGraph checkpointer:**
   - `InMemorySaver` holds thread checkpoints per process; durable cross-restart conversation history and grounded context are persisted in SQLite (`AgentConversation`, `AgentMessage`, `PendingApproval`).
9. **Test artifact warning:**
   - `ai_agent/test_streaming_and_security.py` includes a synthetic placeholder string matching `gsk_*` solely to assert that `SecretRedactingFilter` scrubs API keys from logs (not a real credential).
