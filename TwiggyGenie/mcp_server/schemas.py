"""Typed Pydantic output schemas for MCP tool responses."""

from typing import Any

from pydantic import BaseModel, Field


class ToolError(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ToolEnvelope(BaseModel):
    ok: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None


def ok_result(data: dict[str, Any]) -> dict[str, Any]:
    return ToolEnvelope(ok=True, data=data).model_dump()


def error_result(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return ToolEnvelope(
        ok=False,
        error=ToolError(code=code, message=message, details=details or {}),
    ).model_dump()
