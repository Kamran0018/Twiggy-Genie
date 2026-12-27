"""Machine-readable domain exceptions for the shared commerce layer."""


class CommerceError(Exception):
    """Base error carrying a stable code, message, details dict, and HTTP status."""

    def __init__(self, code: str, message: str, details: dict | None = None, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.http_status = http_status

    def to_dict(self) -> dict:
        return {
            'code': self.code,
            'message': self.message,
            'details': self.details,
        }
