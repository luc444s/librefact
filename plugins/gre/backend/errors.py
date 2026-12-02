from __future__ import annotations


class GreError(Exception):
    """Base domain error with a stable machine-readable code."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class GrePreflightNotReady(GreError):
    pass


class GreNotReady(GreError):
    pass


class GreConflict(GreError):
    pass


class GreNotFound(GreError):
    pass


class GreAdapterTimeout(GreError):
    pass


class GreAdapterError(GreError):
    pass
