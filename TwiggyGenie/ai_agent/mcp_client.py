"""Official MCP Python SDK v2 client over Streamable HTTP."""

import json
import os
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .errors import AgentError
from .mcp_transport import (
    call_mcp_tool_inprocess,
    discover_mcp_tools_inprocess,
    get_mcp_transport,
)

DEFAULT_MCP_URL = 'http://127.0.0.1:8001/mcp'


def get_mcp_server_url() -> str:
    return os.getenv('MCP_SERVER_URL', DEFAULT_MCP_URL).strip() or DEFAULT_MCP_URL


async def discover_mcp_tools(bearer_token: str, *, mcp_url: str | None = None) -> list[dict[str, Any]]:
    """Connect to the official MCP server (HTTP or authenticated in-process WSGI mode) and list tools."""
    if not bearer_token:
        raise AgentError('MCP_AUTH_FAILED', 'Missing bearer token for MCP request.', http_status=401)
    if get_mcp_transport() == 'inprocess':
        return await discover_mcp_tools_inprocess(bearer_token)
    url = mcp_url or get_mcp_server_url()
    headers = {'Authorization': f'Bearer {bearer_token}'}
    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            async with streamable_http_client(
                url,
                http_client=http_client,
            ) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.list_tools()
                    return [
                        {
                            'name': tool.name,
                            'description': tool.description or '',
                            'inputSchema': getattr(tool, 'inputSchema', {}) or {},
                        }
                        for tool in result.tools
                    ]
    except Exception as exc:
        raise AgentError(
            'MCP_UNAVAILABLE',
            f'Could not connect to MCP server: {type(exc).__name__}',
            http_status=503,
        ) from exc


async def call_mcp_tool(
    bearer_token: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    mcp_url: str | None = None,
) -> dict[str, Any]:
    """Execute a tool call against the official MCP server (HTTP or authenticated in-process WSGI mode)."""
    if not bearer_token:
        raise AgentError('MCP_AUTH_FAILED', 'Missing bearer token for MCP request.', http_status=401)
    if get_mcp_transport() == 'inprocess':
        return await call_mcp_tool_inprocess(bearer_token, tool_name, arguments)
    url = mcp_url or get_mcp_server_url()
    headers = {'Authorization': f'Bearer {bearer_token}'}
    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            async with streamable_http_client(
                url,
                http_client=http_client,
            ) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments or {})
                    is_err = getattr(result, 'is_error', getattr(result, 'isError', False))
                    structured = getattr(result, 'structured_content', getattr(result, 'structuredContent', None))
                    if structured is not None:
                        return structured
                    # Fallback to parsing text content
                    for block in getattr(result, 'content', []):
                        text = getattr(block, 'text', None)
                        if text:
                            try:
                                return json.loads(text)
                            except json.JSONDecodeError:
                                return {'ok': not is_err, 'data': {'text': text}}
                    return {'ok': not is_err, 'data': {}}
    except AgentError:
        raise
    except Exception as exc:
        raise AgentError(
            'MCP_CALL_FAILED',
            f'MCP tool call "{tool_name}" failed: {type(exc).__name__}',
            http_status=503,
        ) from exc
