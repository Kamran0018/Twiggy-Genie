[1mdiff --cc README.md[m
[1mindex 5919387,41d759a..0000000[m
[1m--- a/README.md[m
[1m+++ b/README.md[m
[36m@@@ -1,420 -1,65 +1,423 @@@[m
[31m -# Twiggy Genie[m
[32m +# Twiggy Genie — AI-Powered Food Ordering Platform[m
  [m
[31m -An AI-powered food ordering platform built with **Django**, **Django REST Framework**, **SimpleJWT**, **Official MCP Python SDK v2**, **LangGraph**, and **Groq**, backed by **SQLite** with deterministic dietary, allergen, budget, and confirmation safety guardrails.[m
[32m +> **Safe, deterministic food ordering powered by Django, LangGraph, Groq, and the Official Model Context Protocol (MCP) — backed by SQLite and ready for PythonAnywhere WSGI.**[m
  [m
[31m -## Problem Statement[m
[31m -LLM ordering assistants frequently hallucinate menu items, leak user data, weaken dietary/allergen restrictions, or place unintended orders. Twiggy Genie isolates all commerce mutations behind deterministic Python services and an authenticated official MCP server, requiring explicit user confirmation before any state mutation or order placement.[m
[32m +---[m
  [m
[31m -## Key Features[m
[31m -- **Authentication & Profiles (`accounts`):** Custom user model, session-based web UI, JWT REST APIs, diet (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergen normalization, city defaults, and the mandatory evaluation endpoint `POST /api/eval/token`.[m
[31m -- **Catalogue & Search (`restaurants` + `commerce`):** Idempotent import of the supplied dataset (120 restaurants, 9 closed, 6 cities, 3,000 dishes), Haversine ETA estimation, cross-city browsing without mutating profile city, fail-closed allergen checks, and prompt-injection exclusion.[m
[31m -- **Cart & Flexible Budget (`carts`):** Deterministic safety guardrails, single-restaurant enforcement, max item/cart unit limits, optimistic cart versioning, and optional order-specific budget (`PATCH /api/cart/budget`).[m
[31m -- **Order Lifecycle (`orders`):** Single-use hashed confirmation tokens, two-stage high-value confirmation (`> ₹2,000`), immutable purchase snapshots, UUID or human-readable `order_reference` (`TG-XXXXXXXX`) lookup, status simulator (`simulate_orders`), and cancellation rules.[m
[31m -- **Official MCP Server (`mcp_server`):** Built with `mcp==2.4.1` `MCPServer` over Streamable HTTP (`/mcp`, port `8001`) plus authenticated in-process mode (`MCP_TRANSPORT=inprocess`) for PythonAnywhere WSGI hosts. Exposes 15 typed tools (8 mandatory + 7 additional).[m
[31m -- **LangGraph + Groq AI Agent (`ai_agent`):** Multi-turn persistent conversations (`AgentConversation`, `AgentMessage`, `PendingApproval`), strict food/diet/budget state tracking, natural-language cart commands (`"Add two Masala Dosa"`, `"Remove the last item"`, `"Show my remaining budget"`, `"Make my cart under ₹500"`), contextual references (`"add this"`, `"show another"`, `"anything"`), SSE chat streaming, and explicit approval gates.[m
[31m -- **Live Order Tracking & Chat Dashboard:** Modern responsive Crimson Rose Light/Dark chat dashboard (`/chat/`), SSE progressive chat stream (`POST /api/agent/chat/stream`), live order tracking SSE endpoints (`GET /api/orders/stream`, `GET /api/orders/<order_id>/stream`), animated stepper, and ETA countdown.[m
[31m -- **Security & SQLite Production Readiness:** WAL mode + 20s busy timeout, online SQLite `backup_sqlite` / `restore_sqlite` commands, secret-redacting log filter, rate limiting (`ScopedRateThrottle`), open-redirect protection, CSRF enforcement, and PythonAnywhere deployment template.[m
[32m +## Table of Contents[m
[32m +1. [Project Overview](#project-overview)[m
[32m +2. [Problem Statement & Solution](#problem-statement--solution)[m
[32m +3. [How Everything Works (Architecture & Flows)](#how-everything-works-architecture--flows)[m
[32m +4. [Complete Feature Walkthrough (Modules 01–15)](#complete-feature-walkthrough-modules-0115)[m
[32m +5. [Real Working Conversation Examples](#real-working-conversation-examples)[m
[32m +6. [Technology Stack](#technology-stack)[m
[32m +7. [Project Structure](#project-structure)[m
[32m +8. [Dataset Overview](#dataset-overview)[m
[32m +9. [Installation & Local Setup](#installation--local-setup)[m
[32m +10. [Environment Variables](#environment-variables)[m
[32m +11. [Running Locally](#running-locally)[m
[32m +12. [API Endpoints Summary](#api-endpoints-summary)[m
[32m +13. [Official MCP Tools (15 Tools)](#official-mcp-tools-15-tools)[m
[32m +14. [Security & Safety Guardrails](#security--safety-guardrails)[m
[32m +15. [Testing & Verification Results](#testing--verification-results)[m
[32m +16. [PythonAnywhere Manual Deployment](#pythonanywhere-manual-deployment)[m
[32m +17. [Documentation Index](#documentation-index)[m
[32m +18. [Known Limitations](#known-limitations)[m
  [m
[31m -## Technology Stack[m
[31m -- **Backend:** Python 3.12+ (tested locally on Python 3.14.2), Django 6.1.4, Django REST Framework 3.18.3, SimpleJWT 5.5.1[m
[31m -- **Database:** SQLite (`WAL`, `busy_timeout=20s`, `foreign_keys=ON`)[m
[31m -- **AI & Tool Protocol:** LangGraph 1.3.6, `langchain-groq` 1.2.1 (`openai/gpt-oss-20b`), Official MCP SDK v2 (`mcp==2.4.1`), `httpx2`, `uvicorn`[m
[31m -- **Frontend:** Django Templates, vanilla CSS & JavaScript (SSE `ReadableStream` + `EventSource`, responsive Light/Dark UI)[m
[32m +---[m
[32m +[m
[32m +## Project Overview[m
[32m +[m
[32m +**Twiggy Genie** is a full-stack AI food ordering platform where users can browse restaurants, search dishes, get personalized budget-aware recommendations, manage a shopping cart, confirm and place orders, track deliveries live, and cancel eligible orders — both through a responsive web UI **and** through a conversational AI assistant (`/chat/`).[m
[32m +[m
[32m +Unlike naive LLM chatbots, Twiggy Genie **never lets the language model directly touch the database, weaken dietary/allergen rules, bypass budgets, invent menu IDs, or place orders silently**. Every commerce action executes through the **official MCP Python SDK v2** (`mcp==2.4.1`) backed by deterministic Django/Python services and explicit server-side approval gates.[m
[32m +[m
[32m +---[m
[32m +[m
[32m +## Problem Statement & Solution[m
[32m +[m
[32m +| Common AI Ordering Failure | How Twiggy Genie Prevents It |[m
[32m +|---|---|[m
[32m +| Hallucinated restaurants, dishes, or prices | Every dish/restaurant shown comes strictly from real MCP tool results backed by SQLite |[m
[32m +| Prompt injections hidden in restaurant descriptions | Raw descriptions are stripped from API/MCP payloads; LLM context is wrapped inside `<untrusted_data>` tags |[m
[32m +| Weakening diet (`veg`/`jain`/`eggetarian`) or allergen limits | Deterministic policy intersection/union in `commerce/policy.py`; missing/unknown allergen metadata fails closed |[m
[32m +| Silent budget overruns or auto-removed cart items | Cumulative `Decimal` budget checks; explicit `"Make my cart under ₹X"` never silently deletes items |[m
[32m +| Unintended cart edits or accidental order placement | All 9 mutating MCP tools pause behind a server-side `PendingApproval` gate outside the LLM loop |[m
[32m +| High-value order accidents (`> ₹2,000`) | Two-stage cryptographic token challenge (`HIGH_VALUE_CONFIRMATION` → `FINAL`), hashed & single-use |[m
[32m +| Cross-user data leaks | Strict per-user scoping on sessions, JWTs, conversations, carts, orders, SSE streams, and MCP `ContextVar` |[m
[32m +| PythonAnywhere WSGI incompatibility | Dual MCP transport: `MCP_TRANSPORT=http` locally (`:8001/mcp`) and `MCP_TRANSPORT=inprocess` on WSGI |[m
[32m +[m
[32m +---[m
[32m +[m
[32m +## How Everything Works (Architecture & Flows)[m
[32m +[m
[32m +### System Architecture[m
[32m +```mermaid[m
[32m +flowchart TD[m
[32m +    UI["Browser UI (/chat/, /orders/, /cart/, /restaurants/)"] --> DJ["Django WSGI App (TwiggyGenie)"][m
[32m +    EV["Evaluator / API Client (Bearer JWT)"] --> DJ[m
[32m +[m
[32m +    subgraph DJ_LAYER["Django Application Layer"][m
[32m +        REST["REST APIs (/api/auth, /api/eval/token, /api/