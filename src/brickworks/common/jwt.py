import logging
from datetime import timedelta

import jwt  # pyjwt
from fastapi import Request

from brickworks.common.env import settings
from brickworks.common.exceptions import UnauthorizedException
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)


async def generate_jwt(
    scopes: list[str],
    sub: str,
    ttl: timedelta = timedelta(hours=1),
    **kwargs: str | int,
) -> str:
    secret = settings.JWT_SECRET
    now = now_utc()
    exp = now + ttl
    for scope in scopes:
        if not scope.isalnum() and scope not in ("_", "-"):
            raise ValueError(f"Invalid scope: {scope}")

    payload: dict[str, str | int] = {
        "sub": sub,
        "scope": " ".join(scopes),  # space-separated list of scopes
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        **kwargs,
    }
    token = jwt.encode(payload, secret, algorithm="HS256")

    return str(token)


def validate_jwt(token: str, required_scopes: list[str] | None = None) -> dict[str, str | int]:
    """
    Validates and decodes a JWT. Raises jwt exceptions if invalid or expired.
    If required_scopes is provided, ensures all are present in the token's scope claim.
    Raises UnauthorizedException if the token is not valid or the required claims are not present.
    """
    secret = settings.JWT_SECRET
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.InvalidTokenError as e:
        raise UnauthorizedException from e

    if required_scopes:
        missing = [scope for scope in required_scopes if scope not in payload.get("scope", "").split()]
        if missing:
            logger.error("Missing required scopes: %s", ",".join(missing))
            raise UnauthorizedException
    return payload


def get_jwt_payload(
    request: Request,
    required_scopes: list[str] | None = None,
) -> dict[str, str | int]:
    """
    FastAPI dependency to extract and validate JWT from the Authorization header.
    Raises HTTPException if missing or invalid.
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise UnauthorizedException("Missing token")
    token = auth_header.removeprefix("Bearer ").strip()
    try:
        return validate_jwt(token, required_scopes)
    except Exception as e:
        logger.error("Token auth failed", exc_info=e)
        raise UnauthorizedException("Token validation failed") from e
