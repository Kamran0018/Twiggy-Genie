"""Authenticated in-process official MCPServer bridge for WSGI hosts (e.g. PythonAnywhere)."""

import json
import os
from typing import Any

from asgiref.sync import sync_to_async

from .errors import AgentError


def get_mcp_transport() -> str:
    return os.getenv('MCP_TRANSPORT', 'http').strip().lower() or 'http'


async def _authenticate_or_raise(bearer_token: str):
    if not bearer_token:
        raise AgentError('MCP_AUTH_FAILED', 'Missing bearer token for MCP request.', http_status=401)
    from mcp_server.auth import authenticate_bearer_token

    user = await sync_to_async(authenticate_bearer_token)(f'Bearer {bearer_token}')
    if user is None:
        raise AgentError('MCP_AUTH_FAILED', 'Invalid or expired bearer token.', http_status=401)
    return user


async def discover_mcp_tools_inprocess(bearer_token: str) -> list[dict[str, Any]]:
    """Discover tools from the official MCPServer instance after verifying the JWT Bearer token."""
    user = await _authenticate_or_raise(bearer_token)
    from mcp_server.auth import reset_current_user, set_current_user
    from mcp_server.tools import mcp

    ctx = set_current_user(user)
    try:
        tools = await mcp.list_tools()
        return [
            {
                'name': tool.name,
                'description': tool.description or '',
                'inputSchema': getattr(tool, 'input_schema', getattr(tool, 'inputSchema', {})) or {},
            }
            for tool in tools
        ]
    finally:
        reset_current_user(ctx)


async def call_mcp_tool_inprocess(
    bearer_token: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a registered official MCPServer tool in-process with strict JWT Bearer auth."""
    user = await _authenticate_or_raise(bearer_token)
    from mcp_server.auth import reset_current_user, set_current_user
    from mcp_server.tools import mcp

    ctx = set_current_user(user)
    try:
        result = await mcp.call_tool(tool_name, arguments or {})
        # SDK v2 may return CallToolResult, (content, structured), or a plain dict depending on version.
        if isinstance(result, dict):
            return result
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
            return result[1]
        structured = getattr(result, 'structured_content', getattr(result, 'structuredContent', None))
        if isinstance(structured, dict):
            return structured
        is_err = getattr(result, 'is_error', getattr(result, 'isError', False))
        blocks = getattr(result, 'content', result if isinstance(result, list) else [])
        for block in blocks:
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
    finally:
        reset_current_user(ctx)
