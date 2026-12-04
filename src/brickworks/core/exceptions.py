from collections.abc import Mapping
from typing import Any

from fastapi import HTTPException, status


class CustomException(HTTPException):
    headers: dict[str, str] | None = None
    msg: str = "An error occurred"
    type: str = "custom_error"
    loc: list[str] | None = []

    def __init__(
        self, msg: str | None = None, loc: list[str] | None = None, headers: Mapping[str, str] | None = None
    ) -> None:
        self.msg = msg or self.msg  # can override the default message
        self.loc = loc or self.loc or []  # can override the default location
        self.headers = dict(headers) if headers else None  # Ensure headers is a dict
        self.detail: Any = [
            {
                "loc": self.loc,
                "msg": self.msg,
                "type": self.type,
            }
        ]
        super().__init__(status_code=self.status_code, detail=self.detail, headers=self.headers)


class NotFoundException(CustomException):
    type: str = "NOT_FOUND"
    status_code: int = status.HTTP_404_NOT_FOUND


class DuplicateException(CustomException):
    status_code: int = status.HTTP_409_CONFLICT
    type: str = "DUPLICATE"


class RateLimitException(CustomException):
    status_code: int = status.HTTP_429_TOO_MANY_REQUESTS
    type: str = "RATE_LIMIT_EXCEEDED"
    msg: str = "Rate limit exceeded"
