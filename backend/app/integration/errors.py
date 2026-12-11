"""Stable Middleware errors (AIC-MW-001)."""


class IntegrationError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.http_status = http_status
        super().__init__(message)
