"""
PythonAnywhere WSGI configuration template for Twiggy Genie.

Copy this file's contents into your PythonAnywhere Web tab -> WSGI configuration file,
replacing `yourusername` with your actual PythonAnywhere username.
"""

import os
import sys
from pathlib import Path

# Path to the nested Django project root containing manage.py
PROJECT_ROOT = Path('/home/yourusername/TwiggyGenie/TwiggyGenie')
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Load environment variables from .env (kept outside git)
from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT.parent / '.env')
load_dotenv(PROJECT_ROOT / '.env')

# Force safe WSGI defaults on PythonAnywhere
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'TwiggyGenie.settings')
os.environ.setdefault('MCP_TRANSPORT', 'inprocess')

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
