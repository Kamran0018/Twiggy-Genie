"""Typed LangGraph state definition (never stores raw JWT tokens)."""

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    conversation_id: str
    user_ref: str  # Non-sensitive server-side user identifier
    message: str
    messages: list[dict[str, str]]
    discovered_tools: list[str]
    profile_preferences: dict[str, Any]  # city, diet, allergens, default_budget
    current_intent: str | None
    pending_question: str | None  # e.g. 'ask_budget', 'confirm_add_dish'
    expected_answer: str | None  # e.g. 'budget', 'yes_no'
    active_budget: float | None
    explicit_city: str | None
    requested_food: str | None
    requested_cuisine: str | None
    requested_diet: str | None
    last_context: dict[str, Any]
    planned_action: dict[str, Any] | None
    pending_approval: dict[str, Any] | None
    pending_dish: dict[str, Any] | None
    recommendations: list[dict[str, Any]]
    cards: dict[str, Any] | None
    cart_summary: dict[str, Any] | None
    tool_trace: list[dict[str, Any]]
    latest_tool_result: dict[str, Any] | None
    tool_calls_count: int
    max_tool_calls: int
    response: str
    status: str  # completed | awaiting_approval | clarification_needed | error
    error: dict[str, Any] | None
