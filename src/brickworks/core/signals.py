import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Hashable
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

if TYPE_CHECKING:
    from brickworks.core.models.base_dbmodel import BaseDBModel

T = TypeVar("T", bound="BaseDBModel")

logger = logging.getLogger(__name__)


class TimeChangedContext(BaseModel):
    dt_utc: datetime
    dt_utc_before: datetime | None


class Signals[T]:
    def __init__(self) -> None:
        self.listeners: dict[
            tuple[Hashable | str, ...],
            list[Callable[[T | None, TimeChangedContext | None], None | Awaitable[None]]],
        ] = {}
        self.noawait_listeners: dict[
            tuple[Hashable | str, ...],
            list[Callable[[T | None, TimeChangedContext | None], None | Awaitable[None]]],
        ] = {}

    def connect(
        self, *slots: Hashable | str, noawait: bool = False
    ) -> Callable[
        [Callable[[T | None, Any], None | Awaitable[None]]], Callable[[T | None, Any], None | Awaitable[None]]
    ]:
        """
        Connect a listener to a signal.
        If noawait is True, the listener will be called in a separate task.
        Only use this for tasks that do not modify the state of the object or context!
        """

        def decorator(
            listener: Callable[[T | None, Any], None | Awaitable[None]],
        ) -> Callable[[T | None, Any], None | Awaitable[None]]:
            target_listeners = self.noawait_listeners if noawait else self.listeners
            if slots not in target_listeners:
                target_listeners[slots] = []
            target_listeners[slots].append(listener)
            return listener

        return decorator

    async def emit(self, *slots: Hashable | str, obj: T | None, ctx: TimeChangedContext | None = None) -> None:
        # Handle regular (awaited) listeners
        if slots in self.listeners:
            for listener in self.listeners[slots]:
                if inspect.iscoroutinefunction(listener):
                    await listener(obj, ctx)
                else:
                    listener(obj, ctx)

        # Handle noawait listeners
        if slots in self.noawait_listeners:
            for listener in self.noawait_listeners[slots]:
                if inspect.iscoroutinefunction(listener):
                    asyncio.create_task(listener(obj, ctx))
                else:
                    listener(obj, ctx)

    def disconnect(self, listener: Callable[[T | None, Any], None | Awaitable[None]]) -> None:
        for listeners in self.listeners.values():
            if listener in listeners:
                listeners.remove(listener)
        for listeners in self.noawait_listeners.values():
            if listener in listeners:
                listeners.remove(listener)

    async def emit_no_except(
        self, *slots: Hashable | str, obj: T | None, ctx: TimeChangedContext | None = None
    ) -> None:
        """
        Same as emit, but catches exceptions of the listeners and logs them.
        This is useful for signals that are used in a loop, where we don't want a single listener
        failure to crash the entire loop.
        """
        # Handle regular (awaited) listeners
        if slots in self.listeners:
            for listener in self.listeners[slots]:
                if inspect.iscoroutinefunction(listener):
                    try:
                        await listener(obj, ctx)
                    except Exception as e:
                        logger.error(f"Error firing signal {slots}: {e}")
                else:
                    try:
                        listener(obj, ctx)
                    except Exception as e:
                        logger.error(f"Error firing signal {slots}: {e}")

        # Handle noawait listeners
        if slots in self.noawait_listeners:
            for listener in self.noawait_listeners[slots]:
                if inspect.iscoroutinefunction(listener):

                    async def safe_listener(
                        listener: Callable[[T | None, TimeChangedContext | None], Awaitable[None]] = listener,
                    ) -> None:
                        try:
                            await listener(obj, ctx)
                        except Exception as e:
                            logger.error(f"Error firing signal {slots}: {e}")

                    asyncio.create_task(safe_listener())
                else:
                    try:
                        listener(obj, ctx)
                    except Exception as e:
                        logger.error(f"Error firing signal {slots}: {e}")


signal = Signals()
