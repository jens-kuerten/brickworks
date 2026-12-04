import asyncio
import os
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from brickworks.core.env import settings


class AsyncSessionNoCommit(AsyncSession):
    async def commit(self, override: bool = False) -> None:
        if override:
            await super().commit()
        else:
            raise RuntimeError(
                "Do not call commit() directly on AsyncSession. "
                "The session should only be committed by the DBSession context manager."
            )


_global_engine: AsyncEngine | None = None
_global_session_maker: async_sessionmaker[AsyncSessionNoCommit] | None = None


@dataclass
class DBSessionContext:
    session: AsyncSessionNoCommit
    on_post_committed: list[Callable[[], Awaitable[Any]]] = field(
        default_factory=lambda: []
    )  # list of async functions called after committing the session
    # set via db.commit_despite_error_response(); read and reset by DBSessionMiddleware
    commit_despite_error_response: bool = False


_session_context_var: ContextVar[DBSessionContext | None] = ContextVar("_session_context", default=None)

CURRENT_FILE_PATH = os.path.abspath(__file__)


def get_db_url() -> str:
    return f"postgresql+asyncpg://{settings.DB_USER}:{settings.DB_PASSWORD}@{settings.DB_HOST}/{settings.DB_NAME}"


def get_db_connect_args() -> dict[str, Any]:
    """asyncpg connect args that point every connection at the configured schema."""
    return {"server_settings": {"search_path": settings.DB_SCHEMA}}


class MissingSessionError(Exception):
    """Exception raised for when the user tries to access a database session before it is created."""

    def __init__(self) -> None:
        msg = """
        No session found! Either you are not currently in a request context,
        or you need to manually create a session context by using a `db` instance as
        a context manager e.g.:
        async with db():
            await db.session.execute(foo.select()).fetchall()
        """

        super().__init__(msg)


class SessionNotInitialisedError(Exception):
    """Exception raised when the user creates a new DB session without first initialising it."""

    def __init__(self) -> None:
        msg = """
        Session not initialised! Ensure that DBSessionMiddleware has been initialised before
        attempting database access.
        """

        super().__init__(msg)


def set_sessionmaker() -> None:
    engine_args: dict[str, bool | int | str] = {
        "pool_size": 10,
        "max_overflow": 20,
        "pool_pre_ping": True,
    }

    session_args: dict[str, Any] = {}
    engine = create_async_engine(get_db_url(), connect_args=get_db_connect_args(), **engine_args)

    global _global_engine, _global_session_maker  # pylint: disable=global-statement

    if _global_engine is not None:
        # set_sessionmaker() can be called more than once per process (e.g. DBSessionMiddleware
        # is re-initialised whenever a new FastAPI app is built, such as once per test). Without
        # disposing the previous engine, its pool keeps its connections open forever, and each
        # call adds a brand new pool_size+max_overflow worth of connections - a real leak.
        # dispose() is a coroutine, and this function is called synchronously from
        # DBSessionMiddleware.__init__, so we fire it off rather than awaiting it here.
        asyncio.create_task(_global_engine.dispose())

    _global_engine = engine
    _global_session_maker = async_sessionmaker(
        engine, class_=AsyncSessionNoCommit, expire_on_commit=False, **session_args
    )


def reset_sessionmaker() -> None:
    """
    Needed if you start a new event loop and want to ensure that the sessionmaker is re-initialised.
    Otherwise you might see errors like "Future attached to a different loop."
    """
    global _global_engine, _global_session_maker  # pylint: disable=global-statement
    # Not disposed here: the engine's connections belong to the event loop that's going away,
    # so there's no safe way to close them cleanly at this point.
    _global_engine = None
    _global_session_maker = None
    _session_context_var.set(None)  # reset the context variable as well


class RollbackError(Exception):
    """Exception raised to trigger a rollback of the current session."""

    pass


class DBSessionMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        set_sessionmaker()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        status_code: int | None = None

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        # Pure ASGI (no BaseHTTPMiddleware task split): await self.app(...) only
        # returns once the ENTIRE response - including every chunk of a
        # StreamingResponse - has been sent through send_wrapper. So the commit/
        # rollback below always happens strictly after the last byte is sent,
        # never before or mid-stream, and there's no separate "return response"
        # step needed since there's no response object left to hand back up.
        #
        # One inherent limitation, not introduced by this: if a stream has
        # already sent chunks under a 200 and then the generator raises, the
        # transaction still rolls back correctly, but the already-sent body
        # bytes obviously can't be un-sent.
        async with db(commit_on_exit=True):
            context = db.session_context
            try:
                await self.app(scope, receive, send_wrapper)
            finally:
                # Reset even when the app raised: in tests this context is the outer
                # test transaction and is shared by every request the test makes.
                commit_despite_error_response = context.commit_despite_error_response
                context.commit_despite_error_response = False
            # status_code is None only if the downstream app returned without
            # ever sending http.response.start and without raising - treat as
            # a failure rather than silently committing.
            if status_code is None or (status_code >= 400 and not commit_despite_error_response):
                raise RollbackError()


class DBSessionMeta(type):
    # using this metaclass means that we can access db.session as a property at a class level,
    # rather than db().session
    @property
    def session(cls) -> AsyncSessionNoCommit:
        """Return an instance of Session local to the current async context."""
        if _global_session_maker is None:
            raise SessionNotInitialisedError

        return cls.session_context.session

    def add_post_commit_callback(cls, callback: Callable[[], Awaitable[Any]]) -> None:
        """
        Add an async function that should be called after the session has been committed.

        Post-commit callbacks are useful for actions that should only happen if the transaction is successful.
        For example, if you have a cache that depends on database objects, updating the cache before commit
        could lead to inconsistencies if the transaction is rolled back. By registering a post-commit callback,
        you ensure that cache updates (or other side effects) only occur after the database changes are committed
        and guaranteed to persist.
        """
        cls.session_context.on_post_committed.append(callback)

    def commit_despite_error_response(cls) -> None:
        """
        Commit the current request's transaction even if its response is an error (status >= 400).

        DBSessionMiddleware normally rolls back every request that ends in an error response. Use this
        for writes that must persist together with the error they cause, e.g. revoking an auth session
        and answering 401. It applies to the whole request transaction, so call it only once nothing
        else that should be rolled back has been written. An unhandled exception still rolls back.
        """
        cls.session_context.commit_despite_error_response = True

    @property
    def session_context(cls) -> DBSessionContext:
        """Return the current session context."""
        context = _session_context_var.get()
        if context is None:
            raise MissingSessionError
        return context


class DBSession(metaclass=DBSessionMeta):
    def __init__(
        self,
        session_args: dict[str, Any] | None = None,
        commit_on_exit: bool = True,
    ) -> None:
        self.token: Token[DBSessionContext | None] | None = None
        self.savepoint: Any = None  # will be a SessionTransaction if nested
        self.is_nested: bool = False

        self.session_args = session_args or {}
        self.commit_on_exit = commit_on_exit

    async def _init_session(self) -> None:
        assert _global_session_maker is not None  # nosec  we just do the assert to help out VSCode
        session: AsyncSessionNoCommit = _global_session_maker(**self.session_args)

        await session.connection()
        context = DBSessionContext(session=session)
        self.token = _session_context_var.set(context)

    async def __aenter__(self) -> type["DBSession"]:
        if not isinstance(_global_session_maker, async_sessionmaker):
            set_sessionmaker()

        # Check if we're already in a session context
        existing_context = _session_context_var.get()

        if existing_context is not None:
            # We're in a nested transaction, use a savepoint
            self.is_nested = True
            session = existing_context.session
            self.savepoint = await session.begin_nested()
        else:
            # Create a new session
            self.is_nested = False
            await self._init_session()

        return type(self)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        context = _session_context_var.get()
        if not context:
            raise MissingSessionError
        session = context.session

        if self.is_nested:
            # Handle nested transaction (savepoint)
            if exc_type is not None and self.savepoint.is_active:
                await self.savepoint.rollback()
            elif self.commit_on_exit and self.savepoint.is_active:
                await self.savepoint.commit()
            # Don't close the session or run callbacks in nested transactions
        else:
            # Handle outer transaction
            if exc_type is not None:
                await session.rollback()

            if self.commit_on_exit and not exc_type:
                await session.commit(override=True)
                for callback in context.on_post_committed:
                    await callback()

            await session.close()
            _session_context_var.reset(self.token)  # type: ignore

        # Suppress RollbackError to prevent it from bubbling up
        if exc_type is RollbackError:
            return True
        return None


db: DBSessionMeta = DBSession
