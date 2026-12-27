"""Logging filters preventing accidental leakage of secrets, API keys, or tokens."""

import logging
import re

_REDACT_PATTERNS = [
    (re.compile(r'(Bearer\s+)[A-Za-z0-9\-._~+/]+=*', re.IGNORECASE), r'\1***'),
    (re.compile(r'\bgsk_[A-Za-z0-9]{10,}\b'), 'gsk_***'),
    (
        re.compile(
            r'((?:password|secret|api_key|groq_api_key|confirmation_id|high_value_confirmation_id|token)\s*[=:]\s*["\']?)([^"\'\s,&}]+)',
            re.IGNORECASE,
        ),
        r'\1***',
    ),
]


def redact_secrets(text: str) -> str:
    if not text:
        return ''
    out = str(text)
    for pattern, repl in _REDACT_PATTERNS:
        out = pattern.sub(repl, out)
    return out


class SecretRedactingFilter(logging.Filter):
    """Scrub tokens, API keys, and passwords from all formatted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = redact_secrets(rendered)
            record.args = ()
        except Exception:
            if isinstance(record.msg, str):
                record.msg = redact_secrets(record.msg)
                record.args = ()
        return True
