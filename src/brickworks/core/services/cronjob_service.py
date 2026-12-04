import asyncio
import inspect
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from brickworks.core import db
from brickworks.core.constants import CoreSignals
from brickworks.core.models.cronjob_model import CronjobModel, CronjobStatusEnum
from brickworks.core.signals import TimeChangedContext, signal
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)


def get_job_fqpn(func: Callable[..., Coroutine[Any, Any, None]]) -> str:
    if not hasattr(func, "__qualname__"):
        raise TypeError(f"Expected a callable with __qualname__, got {type(func).__name__}")
    return f"{func.__module__}.{func.__qualname__}"


async def _run_cronjob_function(
    func: Callable[..., Coroutine[Any, Any, None]],
    interval: timedelta,
    timeout: timedelta | None = None,  # noqa: ASYNC109
    last_successful_run_at: datetime | None = None,
) -> None:
    # the function might accept a context parameter
    sig = inspect.signature(func)
    accepts_context = len(sig.parameters) > 0
    timechange_ctx = TimeChangedContext(
        dt_utc=now_utc(),
        dt_utc_before=last_successful_run_at,
    )

    _timeout = timeout if timeout is not None else interval
    async with asyncio.timeout(_timeout.total_seconds()):
        if accepts_context:
            await func(timechange_ctx)
        else:
            await func()


async def trigger_cronjob_if_eligible(
    func: Callable[..., Coroutine[Any, Any, None]],
    interval: timedelta,
    timeout: timedelta | None = None,  # noqa: ASYNC109
) -> None:
    """
    Triggers the cronjob function if it is eligible to run based on the last successful run time and the interval.
    Args:
        func: The cronjob function to trigger.
        interval: The time interval between executions.
        timeout: The maximum allowed execution time for the cronjob
    """
    async with db(commit_on_exit=True):
        fqpn = get_job_fqpn(func)
        await CronjobModel.ensure_created(fqpn)

        expected_last_run = now_utc() - interval
        # try to fetch the cronjob that is eligible to run
        query = (
            select(CronjobModel)
            .with_for_update(nowait=True)
            .where(
                (CronjobModel.fqpn == fqpn)
                & (
                    (CronjobModel.last_successful_run_at < expected_last_run)
                    | (CronjobModel.last_successful_run_at.is_(None))
                )
            )
        )
        cronjob = (await db.session.execute(query)).scalars().first()
        if cronjob is None:
            return  # Not eligible to run

        try:
            await _run_cronjob_function(
                func,
                interval,
                timeout,
                last_successful_run_at=cronjob.last_successful_run_at,
            )
            cronjob.last_successful_run_at = now_utc()
            cronjob.last_run_status = CronjobStatusEnum.SUCCESS
        except TimeoutError:
            cronjob.last_run_status = CronjobStatusEnum.TIMEOUT
            logger.error(f"Cronjob {fqpn} timed out after {timeout}.")
        except Exception:
            cronjob.last_run_status = CronjobStatusEnum.FAILED
            logger.exception(f"Cronjob {fqpn} failed with exception.")
        await cronjob.persist()


def cron(
    interval: timedelta, timeout: timedelta | None = None
) -> Callable[[Callable[..., Coroutine[Any, Any, None]]], Callable[..., Coroutine[Any, Any, None]]]:
    """
    Decorator that executes an async function at regular intervals.

    Args:
        interval: The time interval between executions (e.g., timedelta(minutes=5))
    Returns:
        A decorated function that will be executed at the specified interval
    """

    def decorator(func: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., Coroutine[Any, Any, None]]:
        # Get the full qualified name of the function
        fqpn = get_job_fqpn(func)
        logger.debug(f"Setting up cron job {fqpn} with interval {interval}")

        # Connect to the TIME_CHANGED signal
        @signal.connect(CoreSignals.TIME_CHANGED, noawait=True)
        async def on_time_changed(_: Any, ctx: TimeChangedContext) -> None:  # noqa: ANN401
            await trigger_cronjob_if_eligible(func, interval, timeout)

        # Return the original function
        return func

    return decorator


class CronjobService:
    _RUNNING: bool = False
    _SHOULD_RUN: bool = False
    _STOP_EVENT: asyncio.Event = asyncio.Event()
    TICK_INTERVAL_SECONDS: int = 5

    @classmethod
    def start(cls) -> None:
        """
        Starts the cron service, which fires the time_changed signal every second.
        """
        if cls._RUNNING:
            raise RuntimeError("CronjobService is already running.")
        cls._RUNNING = True
        cls._SHOULD_RUN = True
        cls._STOP_EVENT.clear()
        logger.info("Starting CronjobService.")

        async def fire_time_changed(next_tick: float, dt_utc_before: datetime | None) -> None:
            if not cls._SHOULD_RUN:
                cls._RUNNING = False
                cls._STOP_EVENT.set()
                logger.info("CronjobService has stopped.")
                return
            dt_utc = now_utc()
            # Calculate when the next tick should occur
            next_tick = time.monotonic() + cls.TICK_INTERVAL_SECONDS

            # Emit the time_changed signal
            await signal.emit_no_except(
                CoreSignals.TIME_CHANGED,
                obj=None,
                ctx=TimeChangedContext(dt_utc=dt_utc, dt_utc_before=dt_utc_before),
            )
            # Calculate how much time is left until next tick
            sleep_seconds = next_tick - time.monotonic()
            if sleep_seconds > cls.TICK_INTERVAL_SECONDS:
                logger.warning(
                    f"Time changed signal is not keeping up. We are {sleep_seconds} seconds behind."
                    " Is something doing syncronous IO?"
                )
                # Reset to next second
                next_tick = time.monotonic() + 5
                sleep_seconds = 5

            # schedule next tick

            loop = asyncio.get_event_loop()
            loop.call_later(sleep_seconds, lambda: asyncio.create_task(fire_time_changed(next_tick, dt_utc)))

        asyncio.create_task(fire_time_changed(time.monotonic(), None))

    @classmethod
    def stop(cls) -> None:
        """
        Stops the cron service.
        """
        cls._SHOULD_RUN = False
        logger.info("Stopping CronjobService.")

    @classmethod
    async def stop_and_wait(cls) -> None:
        """
        Stops the cron service and waits for it to finish.
        """
        if not cls._RUNNING:
            logger.info("CronjobService is not running.")
            return
        cls._SHOULD_RUN = False
        logger.info("Stopping CronjobService and waiting for tasks to complete.")

        await cls._STOP_EVENT.wait()

        logger.info("CronjobService has fully stopped.")
