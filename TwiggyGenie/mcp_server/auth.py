"""JWT authentication helpers and request-scoped user context for MCP."""

import contextvars

from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

_current_user: contextvars.ContextVar = contextvars.ContextVar('mcp_current_user', default=None)


def get_current_user():
    user = _current_user.get()
    if user is None:
        raise PermissionError('Authentication required.')
    return user


def set_current_user(user):
    return _current_user.set(user)


def reset_current_user(token) -> None:
    _current_user.reset(token)


def authenticate_bearer_token(auth_header: str | None):
    """Validate Authorization: Bearer <JWT> using the project's SimpleJWT settings."""
    if not auth_header or not auth_header.startswith('Bearer '):
        return None
    raw_token = auth_header[7:].strip()
    if not raw_token:
        return None
    try:
        access = AccessToken(raw_token)
        user_id = access.get('user_id')
        if not user_id:
            return None
        user_model = get_user_model()
        return user_model.objects.select_related('profile').get(pk=user_id, is_active=True)
    except (TokenError, ValueError, TypeError):
        return None
    except Exception:
        return None
