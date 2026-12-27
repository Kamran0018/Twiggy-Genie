"""Typed Pydantic schemas for intent interpretation and API responses."""

from typing import Any

from pydantic import BaseModel, Field


class PlannedAction(BaseModel):
    intent: str = Field(default='clarify')
    tool_name: str | None = Field(default=None)
    arguments: dict[str, Any] = Field(default_factory=dict)
    clarification_question: str | None = Field(default=None)


class ToolTraceEntry(BaseModel):
    tool: str
    status: str
    duration_ms: int = 0
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ''
