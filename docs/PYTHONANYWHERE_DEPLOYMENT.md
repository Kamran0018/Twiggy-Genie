# Twiggy Genie — PythonAnywhere Deployment & Security Guide

## 1. Why SQLite + WSGI Matters on PythonAnywhere
PythonAnywhere serves Django apps over **WSGI** only:
- No arbitrary inbound ports (you **cannot** expose a separate `uvicorn` MCP server on port `8001`).
- No native ASGI/WebSocket listeners.
- No persistent daemon guaranteed on **Free** plans (Always-On tasks require a **Paid** plan).
- Limited concurrent WSGI worker processes (long-lived SSE connections should be bounded so workers are never starved).

## 2. Compatible Architecture (No Functionality Removed)
| Feature | Local Dev | PythonAnywhere WSGI |
|---|---|---|
| Database | SQLite (`WAL`, `busy_timeout=20s`, `foreign_keys=ON`) | Same SQLite file (`db.sqlite3`) |
| MCP Tools | `MCP_TRANSPORT=http` → official Streamable HTTP at `127.0.0.1:8001/mcp` | `MCP_TRANSPORT=inprocess` → same official `mcp_server.tools.mcp` server & JWT Bearer auth check in-process |
| AI Chat Streaming | `POST /api/agent/chat/stream` (short-lived SSE) | Same finite SSE stream + automatic fallback to `POST /api/agent/chat` |
| Order Tracking | `GET /api/orders/<id>/stream` (bounded SSE + auto-reconnect) | Bounded SSE (`?max_seconds=25`, `retry: 3000`) releasing WSGI workers between reconnects |
| Order Simulator | `python manage.py simulate_orders --interval 3` | **Scheduled Task** running `simulate_orders --once` (or Always-On task on Paid plan) |

## 3. Step-by-Step Deployment
1. **Upload / clone repo** to `/home/<username>/TwiggyGenie` (never commit `.env` or `db.sqlite3`).
2. **Create virtualenv (Python 3.12+ recommended on PA):**
   ```bash
   mkvirtualenv twiggy --python=/usr/bin/python3.12
   pip install -r /home/<username>/TwiggyGenie/requirements.txt
   ```
3. **Create `.env`** in `/home/<username>/TwiggyGenie/.env` from `.env.example`:
   - Generate `DJANGO_SECRET_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(50))"`
   - Set `DEBUG=False`
   - Set `ALLOWED_HOSTS=<username>.pythonanywhere.com`
   - Set `CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com`
   - Set `GROQ_API_KEY=<your-key>`
   - Set `MCP_TRANSPORT=inprocess`
   - Keep `SQLITE_DB_PATH=` empty (uses `db.sqlite3`)
4. **Initialize database & static files:**
   ```bash
   cd /home/<username>/TwiggyGenie/TwiggyGenie
   python manage.py migrate
   python manage.py import_dataset
   python manage.py collectstatic --noinput
   python manage.py check --deploy
   ```
5. **Configure PythonAnywhere Web tab:**
   - Virtualenv: `/home/<username>/.virtualenvs/twiggy`
   - WSGI file: paste contents of `deploy/pythonanywhere_wsgi.py` (update `<username>`)
   - Static files mapping: URL `/static/` → Directory `/home/<username>/TwiggyGenie/TwiggyGenie/staticfiles`
   - Force HTTPS: **Enabled**
6. **Verify live backup & restore:**
   ```bash
   python manage.py backup_sqlite
   # To restore safely (creates pre-restore safety snapshot first):
   python manage.py restore_sqlite backups/db-<timestamp>.sqlite3 --yes
   ```
   Schedule `backup_sqlite` daily via the **Tasks** tab.

## 4. Platform Limitations Requiring Manual Verification
- **Free plan:** Outbound HTTP allowlist only allows approved API domains — verify `api.groq.com` reachability (Groq may require a Paid plan if not on PythonAnywhere's free allowlist).
- **Worker concurrency for SSE:** Free accounts have 1–2 WSGI workers. While `max_seconds=25` + `retry: 3000` prevents permanent worker lockups, concurrent live-tracking tabs on a single-worker free plan will serialize until the stream yields. Paid plans with more workers (or `interval=5`) avoid contention.
- **Background simulator:** Free plans only offer Scheduled Tasks (daily/hourly). For near-real-time status progression in production, use a **Paid plan** Always-On task running `python manage.py simulate_orders --interval 3`.
- **SQLite write concurrency:** WAL mode + 20s busy timeout handle typical single-node web traffic cleanly, but SQLite is not intended for multi-server horizontal scaling.
