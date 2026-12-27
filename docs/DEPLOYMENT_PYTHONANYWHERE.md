# Manual Deployment Guide — PythonAnywhere (SQLite + WSGI)

This guide covers manual deployment of Twiggy Genie to **PythonAnywhere** using the existing **SQLite** database (`db.sqlite3`). Do not install PostgreSQL.

## 1. PythonAnywhere Account & Web App Setup
1. Sign up or log in to [PythonAnywhere](https://www.pythonanywhere.com/).
2. Open the **Web** tab → **Add a new web app**.
3. Choose **Manual configuration** (not the default Django template, since this project uses a nested `TwiggyGenie/TwiggyGenie` layout).
4. Note your exact domain: `https://<username>.pythonanywhere.com`.

## 2. Clone the GitHub Repository
Open a **Bash console** on PythonAnywhere:
```bash
cd ~
git clone https://github.com/<your-github-username>/<repo-name>.git TwiggyGenie
cd ~/TwiggyGenie
```

## 3. Python Version Selection
Select **Python 3.12** (or newer supported 3.12/3.13 interpreter available on your PythonAnywhere account) in both the **Web** tab and your virtualenv.

## 4. Virtual Environment Creation
```bash
mkvirtualenv --python=/usr/bin/python3.12 twiggy
workon twiggy
```
Set the **Virtualenv** path in the **Web** tab to:
`/home/<username>/.virtualenvs/twiggy`

## 5. Dependency Installation
```bash
cd ~/TwiggyGenie
pip install --upgrade pip
pip install -r requirements.txt
```
*(Note: `requirements.txt` excludes Windows-only `pywin32` and unused Postgres drivers so installation stays clean on Linux.)*

## 6. Environment Variable Configuration
Create `/home/<username>/TwiggyGenie/.env` from `.env.example` (never commit `.env`):
```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
nano .env
```
Recommended production `.env`:
```env
DJANGO_SECRET_KEY=<paste-50+-char-generated-key>
DEBUG=False
ALLOWED_HOSTS=<username>.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com

SQLITE_DB_PATH=
SQLITE_BUSY_TIMEOUT_SECONDS=20

SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS=True
SECURE_HSTS_PRELOAD=True

GROQ_API_KEY=<your-groq-api-key>
GROQ_MODEL=openai/gpt-oss-20b
MCP_TRANSPORT=inprocess
LOG_LEVEL=INFO
```

## 7. SQLite Database Configuration
Twiggy Genie defaults to `/home/<username>/TwiggyGenie/TwiggyGenie/db.sqlite3` with:
- `PRAGMA foreign_keys = ON`
- `PRAGMA busy_timeout = 20000`
- `PRAGMA journal_mode = WAL`
- `PRAGMA synchronous = NORMAL`

Ensure the directory containing `db.sqlite3` is writable by your PythonAnywhere user.

## 8. Migration & Dataset Import Commands
```bash
cd ~/TwiggyGenie/TwiggyGenie
workon twiggy
python manage.py check --deploy
python manage.py migrate
python manage.py import_dataset
python manage.py createsuperuser  # optional, for /admin/
```

## 9. Static Files Collection
```bash
cd ~/TwiggyGenie/TwiggyGenie
python manage.py collectstatic --noinput
```
In the PythonAnywhere **Web** tab → **Static files**, add:
- URL: `/static/` → Directory: `/home/<username>/TwiggyGenie/TwiggyGenie/staticfiles`
- URL: `/media/` → Directory: `/home/<username>/TwiggyGenie/TwiggyGenie/media` *(optional, if uploads are added later)*

## 10. WSGI Configuration (Exact Project Paths)
Open the **WSGI configuration file** link in the **Web** tab, replace its contents with [deploy/pythonanywhere_wsgi.py](../deploy/pythonanywhere_wsgi.py), and replace `yourusername` with your PythonAnywhere username:
```python
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path('/home/yourusername/TwiggyGenie/TwiggyGenie')
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT.parent / '.env')
load_dotenv(PROJECT_ROOT / '.env')

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'TwiggyGenie.settings')
os.environ.setdefault('MCP_TRANSPORT', 'inprocess')

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```
Settings module: `TwiggyGenie.settings`.

## 11. MCP Server Compatibility Considerations
PythonAnywhere serves Django via **WSGI** only and does **not** expose arbitrary inbound ports (such as `8001`) or ASGI/WebSocket listeners.
- Keep **`MCP_TRANSPORT=inprocess`** in `.env`.
- `ai_agent/mcp_transport.py` runs the **exact same official `mcp_server.tools.mcp` server** inside Django with the **exact same JWT Bearer authentication check** (`authenticate_bearer_token` + `ContextVar` isolation).
- Do **not** try to start `uvicorn mcp_server.asgi:app --port 8001` on PythonAnywhere Web apps.

## 12. Groq API Connectivity Checks
In a PythonAnywhere Bash console (`workon twiggy`):
```bash
python -c "import os, urllib.request; print(urllib.request.urlopen('https://api.groq.com', timeout=10).status)"
```
- **Free plan note:** PythonAnywhere Free accounts restrict outbound HTTP requests to an approved domain allowlist. If `api.groq.com` is blocked with a proxy `403` error, live Groq chat requires upgrading to a **Paid plan** (or requesting allowlist review if eligible).

## 13. Web Application Reload
In the PythonAnywhere **Web** tab:
1. Enable **Force HTTPS**.
2. Click **Reload `<username>.pythonanywhere.com`**.

## 14. Post-Deployment Verification
1. Open `https://<username>.pythonanywhere.com/` — confirms homepage + static CSS load.
2. Open `/accounts/signup/`, register a user, update profile preferences.
3. Open `/restaurants/` — confirms dataset imported (120 restaurants, 6 cities).
4. Test `POST /api/eval/token` with `{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}` — confirms `201` with `{"token":"..."}`.
5. Open `/chat/` — test search, recommendations, approvals, and cart sync.
6. Place a test order, run `python manage.py simulate_orders --once` in Bash, and confirm `/orders/<id>/` updates automatically.
7. Check PythonAnywhere **Error log** and **Server log** for any startup issues.

## 15. Common Errors & Troubleshooting
- **`ImproperlyConfigured: DJANGO_SECRET_KEY must be set when DEBUG=False`:** Verify `.env` exists at `/home/<username>/TwiggyGenie/.env` and `DJANGO_SECRET_KEY` is non-empty and not prefixed with `django-insecure-`.
- **`DisallowedHost` (400):** Add `<username>.pythonanywhere.com` to `ALLOWED_HOSTS`.
- **`CSRF verification failed` (403):** Set `CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com` and enable Force HTTPS.
- **`ModuleNotFoundError: No module named 'TwiggyGenie'`:** Ensure `PROJECT_ROOT` points to the **inner** directory `/home/<username>/TwiggyGenie/TwiggyGenie` containing `manage.py`.
- **Unstyled pages:** Re-run `collectstatic --noinput` and check the `/static/` mapping in the Web tab.
- **Groq proxy error on Free plan:** See Section 12 — outbound HTTPS to `api.groq.com` requires an unrestricted paid plan.
- **Slow/serialized live tracking tabs:** Free plans provide 1–2 WSGI workers; our SSE endpoints bound lifetime (`max_seconds=25`, `retry: 3000`) to release workers, but multiple concurrent tracking tabs still share workers on Free plans.
- **Order statuses never advance:** PythonAnywhere Free plans do not run persistent background daemons. Run `python manage.py simulate_orders --once` via a **Scheduled Task** (or run `simulate_orders --interval 3` as an **Always-On task** on a Paid plan).

## 16. SQLite Backup & Restore Instructions
Use the built-in online SQLite backup commands (safe even under WAL mode):
```bash
cd ~/TwiggyGenie/TwiggyGenie
workon twiggy

# Create verified backup + .sha256 file in backups/
python manage.py backup_sqlite

# Restore (creates a pre-restore safety snapshot first and verifies PRAGMA integrity_check)
python manage.py restore_sqlite backups/db-<timestamp>.sqlite3 --yes
```
Schedule `python /home/<username>/TwiggyGenie/TwiggyGenie/manage.py backup_sqlite` daily in the **Tasks** tab.
