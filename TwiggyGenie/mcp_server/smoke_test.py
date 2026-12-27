r"""
Real official MCP Python client integration smoke test over Streamable HTTP.

Requires both servers running locally:
  1. Django:  .\venv\Scripts\python.exe TwiggyGenie\manage.py runserver 8000
  2. MCP:     .\venv\Scripts\python.exe -m uvicorn mcp_server.asgi:app --app-dir TwiggyGenie --host 127.0.0.1 --port 8001

Run:
  .\venv\Scripts\python.exe TwiggyGenie\mcp_server\smoke_test.py
"""

import asyncio
import json
import urllib.request

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

DJANGO_URL = 'http://127.0.0.1:8000'
MCP_URL = 'http://127.0.0.1:8001/mcp'


def _mint_eval_token() -> str:
    payload = json.dumps({
        'diet': 'veg',
        'allergens': ['peanut'],
        'city': 'Bengaluru',
        'budget': 500,
    }).encode('utf-8')
    req = urllib.request.Request(
        f'{DJANGO_URL}/api/eval/token',
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode('utf-8'))['token']


async def run_smoke_test() -> None:
    token = _mint_eval_token()
    headers = {'Authorization': f'Bearer {token}'}

    async with httpx2.AsyncClient(
        headers=headers,
        timeout=httpx2.Timeout(30.0, read=300.0),
    ) as http_client:
        async with streamable_http_client(
            MCP_URL,
            http_client=http_client,
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                tool_names = {t.name for t in tools.tools}
                mandatory = {
                    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
                    'preview_order', 'place_order', 'track_order', 'cancel_order',
                }
                missing = mandatory - tool_names
                assert not missing, f'Missing mandatory tools: {missing}'
                print('Tools discovered:', len(tool_names))

                search_res = await session.call_tool('search_restaurants', {'limit': 3})
                print('search_restaurants OK:', not search_res.is_error)
                print('Done — real MCP Streamable HTTP smoke test passed.')


if __name__ == '__main__':
    asyncio.run(run_smoke_test())
