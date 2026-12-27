"""Groq ChatGroq client factory configured strictly via environment variables."""

import os

from .errors import AgentError


def get_groq_config() -> tuple[str, str]:
    api_key = os.getenv('GROQ_API_KEY', '').strip()
    model = os.getenv('GROQ_MODEL', 'openai/gpt-oss-20b').strip() or 'openai/gpt-oss-20b'
    return api_key, model


def create_chat_model(temperature: float = 0.0):
    """Instantiate ChatGroq or raise a structured AgentError if not configured."""
    api_key, model = get_groq_config()
    if not api_key:
        raise AgentError(
            'GROQ_NOT_CONFIGURED',
            'GROQ_API_KEY is not configured in the environment.',
            http_status=503,
        )

    from langchain_groq import ChatGroq

    return ChatGroq(
        api_key=api_key,
        model=model,
        temperature=temperature,
        max_retries=2,
        timeout=20,
    )
