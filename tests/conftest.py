import os
from pathlib import Path

# Brickworks loads its brick configuration from BW_CONFIG_PATH (default: ./bricks.py).
os.environ.setdefault("BW_CONFIG_PATH", str(Path(__file__).parent / "bricks.py"))

from collections.abc import AsyncIterable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from brickworks.core.database_session import db
from brickworks.core.env import settings
from brickworks.core.main import create_app


@pytest.fixture(scope="function", autouse=True)
async def mock_send_email() -> AsyncIterable[AsyncMock]:
    with patch("brickworks.email.emailrenderer.send_email", new_callable=AsyncMock) as mocked:
        yield mocked


@pytest.fixture(scope="function", autouse=True)
async def db_session() -> AsyncIterable[None]:
    async with db():
        yield
        await db.session.rollback()


@pytest.fixture(scope="session")
async def app() -> AsyncIterable[FastAPI]:
    # Session-scoped deliberately: create_app() re-initialises DBSessionMiddleware,
    # which rebuilds the whole SQLAlchemy engine/connection pool (set_sessionmaker()
    # in database_session.py). Building a fresh app per test churned a new pool on
    # every single test that uses `client` - by far the largest cost in the suite.
    # Safe to share: nothing in these tests mutates app.dependency_overrides or
    # other app-level state, and per-test DB isolation comes from the db_session
    # fixture's rollback, not from a fresh app.
    _app = create_app()
    yield _app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterable[AsyncClient]:
    async def clear_session(_: Any) -> None:  # noqa: ANN401
        # call all post-commit, that would have been called after a request, but are not called in tests,
        # because we never commit the session
        for callback in db.session_context.on_post_committed:
            await callback()
        db.session_context.on_post_committed.clear()

    async with AsyncClient(
        base_url="http://test" + settings.API_BASE_PATH,
        event_hooks={"response": [clear_session]},
        transport=ASGITransport(app=app),
    ) as client:
        yield client
