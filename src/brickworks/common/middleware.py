import json
from base64 import b64decode, b64encode
from typing import Any

import itsdangerous
from fastapi import Request
from itsdangerous.exc import BadTimeSignature, SignatureExpired
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from brickworks.common.env import settings


async def get_session(request: Request) -> dict[str, Any]:
    """
    Can be used as a dependency to get the session data.
    """
    return request.session


class SessionMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        cookie_name: str,
        max_age: int = 14 * 24 * 60 * 60,  # 14 days, in seconds
        same_site: str = "lax",
        https_only: bool = False,
        domain: str | None = None,
    ) -> None:
        """Session Middleware, that stores the session data directly in the cookie.
        The session data is encoded, signed, and timestamped to prevent tampering and ensure freshness.

        Args:
            app: The ASGIApp
            cookie_name: The name of the cookie used to store the session data.
            max_age: The Max-Age of the cookie (Default to 14 days).
            same_site: The SameSite attribute of the cookie (Defaults to lax).
            https_only: Whether to make the cookie https only (Defaults to False).
            domain: The domain associated to the cookie (Default to None).
        """
        self.app = app
        self.signer = itsdangerous.TimestampSigner(settings.SESSION_COOKIE_SECRET)
        self.cookie_name = cookie_name
        self.max_age = max_age
        self.domain = domain

        self.security_flags = f"httponly; samesite={same_site}"
        if https_only:  # Secure flag can be used with HTTPS only
            self.security_flags += "; secure"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        connection = HTTPConnection(scope)
        initial_session_was_empty = True

        # Load session data from cookie if present
        if self.cookie_name in connection.cookies:
            data = connection.cookies[self.cookie_name].encode("utf-8")
            try:
                data = self.signer.unsign(data, max_age=self.max_age)
                session_data = json.loads(b64decode(data))
                scope["session"] = session_data
                initial_session_was_empty = len(session_data) == 0
            except (BadTimeSignature, SignatureExpired, json.JSONDecodeError):
                scope["session"] = {}
        else:
            scope["session"] = {}

        async def send_wrapper(message: Message, **_: Any) -> None:  # noqa: ANN401
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)

                if scope["session"]:
                    # Encode and sign the session data
                    session_json = json.dumps(scope["session"])
                    data = b64encode(session_json.encode("utf-8"))
                    signed_data = self.signer.sign(data)
                    header_value = self._construct_cookie(data=signed_data)
                    headers.append("Set-Cookie", header_value)
                elif not initial_session_was_empty:
                    # Session was cleared, delete the cookie
                    header_value = self._construct_cookie(data=None)
                    headers.append("Set-Cookie", header_value)

            await send(message)

        await self.app(scope, receive, send_wrapper)

    def _construct_cookie(self, data: bytes | None = None) -> str:
        if data is None:
            # If the session is empty, we need to delete the cookie
            cookie = (
                f"{self.cookie_name}=null; Path=/; Expires="
                f"Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; {self.security_flags}"
            )
        else:
            cookie = f"{self.cookie_name}={data.decode('utf-8')}; Path=/; Max-Age={self.max_age}; {self.security_flags}"
        if self.domain:
            cookie = f"{cookie}; Domain={self.domain}"
        return cookie
