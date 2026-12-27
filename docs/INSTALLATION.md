# Installation Guide

## Prerequisites
- **Python 3.12+** (verified locally on Python 3.14.2)
- `pip` and `venv`
- A **Groq API key** (only required for live LLM chat; automated tests run offline with mocked planners)

## 1. Clone the Repository
```bash
git clone <your-github-repo-url> TwiggyGenie
cd TwiggyGenie
```

## 2. Create and Activate a Virtual Environment
**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Linux / macOS / PythonAnywhere:**
```bash
python3 -m venv venv
source venv/bin/activate
```

## 3. Install Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Note: Twiggy Genie uses **SQLite** by default (`db.sqlite3`). No PostgreSQL server or external database driver is required.

## 4. Configure Environment Variables
Copy `.env.example` to `.env` in the workspace root (`TwiggyGenie/.env`, or inside the inner Django root `TwiggyGenie/TwiggyGenie/.env` — `settings.py` checks both):

```bash
cp .env.example .env
```

Generate a strong Django secret key:
```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Key variables:
| Variable | Purpose | Local Dev Example |
|---|---|---|
| `DJANGO_SECRET_KEY` | Required when `DEBUG=False` (min 50 chars, never `django-insecure-`) | generated key |
| `DEBUG` | Django debug flag | `True` locally / `False` in prod |
| `ALLOWED_HOSTS` | Comma-separated hostnames | `localhost,127.0.0.1` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins (prod) | `https://yourusername.pythonanywhere.com` |
| `GROQ_API_KEY` | Groq API key for live AI chat | your key (keep secret) |
| `GROQ_MODEL` | Groq model ID | `openai/gpt-oss-20b` |
| `MCP_TRANSPORT` | `http` (local :8001) or `inprocess` (PythonAnywhere WSGI) | `http` |
| `MCP_SERVER_URL` | Streamable HTTP MCP URL (when `MCP_TRANSPORT=http`) | `http://127.0.0.1:8001/mcp` |
| `SQLITE_DB_PATH` | Optional custom path for SQLite file | empty (`TwiggyGenie/db.sqlite3`) |

## 5. Run Database Migrations
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py migrate
```

## 6. Import the Dataset
The repository ships the canonical dataset under `dataset/` (`restaurants.json`, `dishes.json`, `intents.json`). Import it idempotently:
```powershell
# Optional validation without writing to DB:
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset --dry-run

# Actual import (120 restaurants, 3,000 dishes, 6 cities, 9 closed):
.\venv\Scripts\python.exe TwiggyGenie\manage.py import_dataset
```

## 7. Collect Static Files (Production)
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py collectstatic --noinput
```

## 8. Verify Installation
```powershell
.\venv\Scripts\python.exe TwiggyGenie\manage.py check
```
