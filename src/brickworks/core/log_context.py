import logging
from contextvars import ContextVar
from urllib.parse import urlparse

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

# Populated per-request (see RequestLogContextMiddleware and the get_tenant /
# get_current_session_optional dependencies in brickworks.common), so that app
# logs and uvicorn's access/error logs can all be attributed to a tenant without
# every call site passing it explicitly.
domain_var: ContextVar[str | None] = ContextVar("log_domain", default=None)
tenant_uuid_var: ContextVar[str | None] = ContextVar("log_tenant_uuid", default=None)


class RequestContextFilter(logging.Filter):
    """Attaches the current request's domain/tenant_uuid to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.domain = domain_var.get()
        record.tenant_uuid = tenant_uuid_var.get()
        return True


class RequestLogContextMiddleware:
    """
    Populates the `domain` log field from the Origin/Referer header for every
    request. Uses the same header precedence and netloc extraction as
    get_origin/TenantModel.get_by_domain, but skips the DB lookup those do,
    since this runs for every request and needs to stay cheap. tenant_uuid is
    left to get_tenant / get_current_session_optional, which already resolve
    it, so we don't do a second tenant lookup here.

    Must be registered on the outermost app (app_base in create_app), wrapping
    everything including DBSessionMiddleware. DBSessionMiddleware is pure ASGI
    (like this one), so it no longer forces a task split of its own - but this
    middleware still sits outside it so domain_var is set as early as
    possible, before the DB/tenant layer runs at all, and is guaranteed
    visible everywhere including uvicorn's access log line regardless of what
    any middleware further in does. tenant_uuid_var doesn't have this luxury
    (it's only known once a dependency resolves it, deep inside the request),
    so it won't appear on the bare uvicorn access log line, only in the
    request's own log lines.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = HTTPConnection(scope).headers
        origin = headers.get("origin") or headers.get("referer")
        domain = urlparse(origin).netloc if origin else None

        token = domain_var.set(domain)
        try:
            await self.app(scope, receive, send)
        finally:
            domain_var.reset(token)
