import asyncio
import uuid
from collections.abc import AsyncIterable
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient
from starlette.routing import Mount

from brickworks.common.models.configuration_model import ConfigurationModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.core.database_session import db
from brickworks.core.env import settings
from tests.brickworks.common.util import create_test_tenant


@pytest.fixture(autouse=True)
async def db_session() -> AsyncIterable[None]:
    # Overrides conftest.py's own db_session fixture (pytest resolves by closest
    # scope). That fixture wraps every test in an outer `async with db():`, which
    # would make DBSessionMiddleware's own db() a nested savepoint instead of a
    # real outer transaction - hiding the exact bug this test exists to catch
    # (DBSessionMiddleware closing its session before a streaming response is
    # fully sent). Writes made in this test are therefore REAL commits against
    # the test database; clean up explicitly instead of relying on rollback.
    yield


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterable[AsyncClient]:
    # Overrides conftest.py's own client fixture: its `clear_session` response
    # hook assumes the outer db_session fixture (disabled above) is still
    # holding a session context open after the request completes, to fire
    # on_post_committed callbacks that a real request would have fired itself.
    # Since this test's request goes through a real outer transaction and
    # really commits, that shim isn't needed - the middleware already ran any
    # such callbacks for real.
    async with AsyncClient(
        base_url="http://test" + settings.API_BASE_PATH,
        transport=ASGITransport(app=app),
    ) as client:
        yield client


def _get_app_api(app: FastAPI) -> FastAPI:
    # Mount.path has any trailing slash stripped (e.g. settings.API_BASE_PATH
    # "/api/" becomes "/api"), and it's the only Mount on app_base, so match on
    # type rather than fuss over exact path normalisation.
    return cast(FastAPI, next(r.app for r in app.routes if isinstance(r, Mount)))


async def test_streaming_response_commits_only_after_full_stream(app: FastAPI, client: AsyncClient) -> None:
    """
    Regression test for DBSessionMiddleware being a BaseHTTPMiddleware: call_next()
    used to return as soon as headers were sent, so the middleware committed and
    closed the DB session before a StreamingResponse generator that was still
    running (in a separate anyio task) had finished querying the DB for later
    chunks. Now that DBSessionMiddleware is pure ASGI, awaiting self.app(...)
    doesn't return until the whole stream is sent, so both writes below must
    succeed and both must actually be committed.
    """
    # The no-op db_session fixture above means nothing has initialised the
    # global sessionmaker yet (conftest.py's own db_session fixture normally
    # does that as a side effect of its own `async with db():`), so this needs
    # its own outer transaction - which also means the tenant is durably
    # committed and visible to the separate DB session the HTTP request below
    # opens via DBSessionMiddleware. A unique domain avoids colliding with a
    # leftover row from a previous run of this same test, since - unlike the
    # rest of the suite - this test does real commits rather than rollbacks.
    unique = uuid.uuid4().hex
    async with db(commit_on_exit=True):
        tenant_uuid = await create_test_tenant(name=f"mw-test-{unique}", domain=f"mw-test-{unique}.example.com")
    app_api = _get_app_api(app)

    async def generator() -> AsyncIterable[bytes]:
        await ConfigurationModel(key="chunk-1", value="first", tenant_uuid=tenant_uuid).persist()
        yield b"chunk-1\n"
        await asyncio.sleep(0)  # force a scheduling gap
        await ConfigurationModel(key="chunk-2", value="second", tenant_uuid=tenant_uuid).persist()
        yield b"chunk-2\n"

    @app_api.get("/__test_streaming_db")
    async def streaming_endpoint() -> StreamingResponse:
        return StreamingResponse(generator(), media_type="text/plain")

    try:
        response = await client.get("__test_streaming_db")
        assert response.status_code == 200
        assert response.content == b"chunk-1\nchunk-2\n"

        async with db():
            rows = await ConfigurationModel.get_list(
                where=ConfigurationModel.tenant_uuid == tenant_uuid, tenant_uuid=None
            )
            assert {r.key for r in rows} == {"chunk-1", "chunk-2"}
    finally:
        async with db(commit_on_exit=True):
            rows = await ConfigurationModel.get_list(
                where=ConfigurationModel.tenant_uuid == tenant_uuid, tenant_uuid=None
            )
            for row in rows:
                await row.delete()
        async with db(commit_on_exit=True):
            tenant = await TenantModel.get_by_uuid(tenant_uuid)
            if tenant:
                await tenant.delete()
