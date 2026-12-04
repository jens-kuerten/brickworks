import asyncio
import inspect
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from brickworks.core.models import CronjobModel
from brickworks.core.models.cronjob_model import CronjobStatusEnum
from brickworks.core.services.cronjob_service import (
    _run_cronjob_function,  # noqa: ASYNC109
    trigger_cronjob_if_eligible,
)
from brickworks.core.signals import TimeChangedContext


class TestCronjobService:
    async def test_ensure_created(self) -> None:
        job_id = "test.cronjob"
        # Ensure the cronjob does not exist
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == job_id))
        assert cronjob is None

        # Ensure creation
        await CronjobModel.ensure_created(job_id)
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == job_id))
        assert cronjob is not None
        assert cronjob.fqpn == job_id

        # Ensure idempotency
        await CronjobModel.ensure_created(job_id)
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == job_id))
        assert cronjob is not None
        assert cronjob.fqpn == job_id


class TestRunCronjobFunction:
    async def test_simple_execution(self) -> None:
        """Test that a function without arguments is called correctly."""
        func = AsyncMock()
        # Mock the signature to appear as if it takes no arguments
        func.__signature__ = inspect.Signature()

        await _run_cronjob_function(func, interval=timedelta(seconds=10))
        func.assert_awaited_once_with()

    async def test_execution_with_context(self) -> None:
        """Test that a function accepting context receives the correct context."""
        captured_ctx = None

        async def job(ctx: TimeChangedContext) -> None:
            nonlocal captured_ctx
            captured_ctx = ctx

        now = datetime(2024, 1, 1, 12, 0, 0)
        last_run = datetime(2024, 1, 1, 10, 0, 0)

        with patch("brickworks.core.services.cronjob_service.now_utc", return_value=now):
            await _run_cronjob_function(
                job,
                interval=timedelta(minutes=5),
                last_successful_run_at=last_run,
            )

        assert captured_ctx is not None
        assert captured_ctx.dt_utc == now
        assert captured_ctx.dt_utc_before == last_run

    async def test_timeout(self) -> None:
        """Test that the function times out if it takes too long."""

        async def slow_job(ctx: TimeChangedContext) -> None:
            await asyncio.sleep(0.5)

        with pytest.raises(TimeoutError):
            await _run_cronjob_function(
                slow_job,
                interval=timedelta(seconds=1),
                timeout=timedelta(milliseconds=100),
            )

        async def slow_job_no_args() -> None:
            await asyncio.sleep(0.5)

        with pytest.raises(TimeoutError):
            await _run_cronjob_function(
                slow_job_no_args,
                interval=timedelta(seconds=1),
                timeout=timedelta(milliseconds=100),
            )

    async def test_default_timeout_is_interval(self) -> None:
        """Test that if timeout is not provided, interval is used as timeout."""

        async def slow_job() -> None:
            # Sleep longer than interval
            await asyncio.sleep(0.2)

        # Should timeout because interval is 0.1s
        with pytest.raises(TimeoutError):
            await _run_cronjob_function(slow_job, interval=timedelta(milliseconds=100))


class TestTriggerCronjob:
    async def test_trigger_success_flow(self) -> None:
        """Test successful trigger flow for an existing eligible job."""
        job_mock = AsyncMock()
        job_mock.__module__ = "tests.test_cron"
        job_mock.__qualname__ = "success_job"
        job_mock.__signature__ = inspect.Signature()

        fqpn = "tests.test_cron.success_job"
        interval = timedelta(minutes=10)

        long_ago = datetime(2000, 1, 1, 0, 0, 0, tzinfo=UTC)

        await CronjobModel.ensure_created(fqpn)
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == fqpn))
        assert cronjob

        await trigger_cronjob_if_eligible(job_mock, interval)

        job_mock.assert_awaited_once()

        assert cronjob.last_run_status == CronjobStatusEnum.SUCCESS
        assert cronjob.last_successful_run_at is not None
        assert cronjob.last_successful_run_at > long_ago

    async def test_trigger_not_eligible(self) -> None:
        """Test that job is not triggered if interval has not passed."""
        job_mock = AsyncMock()
        job_mock.__module__ = "tests.test_cron"
        job_mock.__qualname__ = "recent_job"
        job_mock.__signature__ = inspect.Signature()

        fqpn = "tests.test_cron.recent_job"
        interval = timedelta(minutes=10)

        # Set last run to now
        now = datetime.now(UTC)

        await CronjobModel.ensure_created(fqpn)
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == fqpn))
        assert cronjob
        cronjob.last_successful_run_at = now
        await cronjob.persist()

        with patch("brickworks.core.services.cronjob_service.now_utc", return_value=now):
            await trigger_cronjob_if_eligible(job_mock, interval)

        job_mock.assert_not_awaited()

    async def test_trigger_failure(self) -> None:
        """Test handling of job failure."""
        job_mock = AsyncMock(side_effect=ValueError("Boom"))
        job_mock.__module__ = "tests.test_cron"
        job_mock.__qualname__ = "fail_job"
        job_mock.__signature__ = inspect.Signature()

        fqpn = "tests.test_cron.fail_job"
        interval = timedelta(minutes=10)

        long_ago = datetime(2000, 1, 1, tzinfo=UTC)
        await CronjobModel.ensure_created(fqpn)
        cronjob = await CronjobModel.get_one_or_none(where=(CronjobModel.fqpn == fqpn))
        assert cronjob
        cronjob.last_successful_run_at = long_ago
        await cronjob.persist()

        await trigger_cronjob_if_eligible(job_mock, interval)

        job_mock.assert_awaited_once()

        assert cronjob.last_run_status == CronjobStatusEnum.FAILED
        # Last successful run should NOT update
        assert cronjob.last_successful_run_at == long_ago
