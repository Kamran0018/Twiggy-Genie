"""ASGI entrypoint for the official Twiggy Genie MCP server (port 8001, path /mcp)."""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'TwiggyGenie.settings')

import django  # noqa: E402

django.setup()

from asgiref.sync import sync_to_async  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402

from mcp_server.auth import authenticate_bearer_token, reset_current_user, set_current_user  # noqa: E402
from mcp_server.tools import mcp  # noqa: E402

# Use stateless_http=True so MCP sessions are never shared across different users.
_inner_app = mcp.streamable_http_app(streamable_http_path='/mcp', stateless_http=True)


class BearerAuthMCPApp:
    """ASGI wrapper enforcing per-request JWT Bearer authentication on /mcp."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.asgi_app(scope, receive, send)
            return

        headers = dict(scope.get('headers') or [])
        auth_bytes = headers.get(b'authorization', b'')
        auth_header = auth_bytes.decode('latin-1') if auth_bytes else None

        user = await sync_to_async(authenticate_bearer_token)(auth_header)
        if user is None:
            response = JSONResponse(
                {'code': 'AUTH_REQUIRED', 'message': 'Valid Bearer token is required.'},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        token = set_current_user(user)
        try:
            await self.asgi_app(scope, receive, send)
        finally:
            reset_current_user(token)


app = BearerAuthMCPApp(_inner_app)
