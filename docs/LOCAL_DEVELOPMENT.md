# Local Development Guide

Run Twiggy Genie locally using 3 separate terminal windows (with the virtual environment active or invoking `.\venv\Scripts\python.exe` directly).

## Terminal 1 — Django Web & REST Server (`127.0.0.1:8000`)
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 127.0.0.1:8000
```
Key browser pages:
- Home: `http://127.0.0.1:8000/`
- Signup / Login / Profile: `/accounts/signup/`, `/accounts/login/`, `/accounts/profile/`
- Restaurants & Menus: `/restaurants/`, `/restaurants/<id>/menu/`
- Cart & Flexible Budget: `/cart/`
- Orders & Live Tracking: `/orders/`, `/orders/<order_id>/`
- AI Genie Chat Dashboard: `/chat/`

## Terminal 2 — Official MCP Server (`127.0.0.1:8001/mcp`)
Required when `MCP_TRANSPORT=http`:
```powershell
.\venv\Scripts\uvicorn.exe mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001
```
Verify the live Streamable HTTP MCP server:
```powershell
.\venv\Scripts\python.exe TwiggyGenie\mcp_server\smoke_test.py
```

*(Alternative single-process mode for testing PythonAnywhere behavior locally: set `MCP_TRANSPORT=inprocess` in `.env` and omit Terminal 2.)*

## Terminal 3 — Order Status Simulator
Advances active orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (at elapsed offsets `10s / 25s / 50s / 80s`):
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --interval 3
```
Run a single tick manually:
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py simulate_orders --once
```

## SQLite Online Backup & Restore
Never copy a live WAL-mode SQLite file with `cp`/`shutil.copy`. Use the built-in management commands:
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py backup_sqlite
.\venv\Scripts\python.exe TwiggyGenie\manage.py restore_sqlite TwiggyGenie\backups\db-<timestamp>.sqlite3 --yes
```

## Useful Notes
- Set `DEBUG=True` in `.env` for local HTTP development (when `DEBUG=False`, Django requires HTTPS cookies, SSL redirects, HSTS, and a strong non-insecure `DJANGO_SECRET_KEY`).
- Always hard-refresh `/chat/` (`Ctrl+Shift+R`) after changing CSS or JS files.
