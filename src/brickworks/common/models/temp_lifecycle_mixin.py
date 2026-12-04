"""
Mixin for models that support a temporary lifecycle.

This mixin adds a status field that allows objects to be created in a "temp" state,
which can be useful for scenarios where you need to create an object before all
required data is available (e.g., to allow file uploads before form submission).

Temp objects:
- Do not appear in normal queries (must be explicitly requested)
- Can be cleaned up automatically if not finalized within a certain time
- Transition to "active" status when finalized

Usage:
    class MyModel(WithTempLifecycleMixin, WithTenantBaseDBModel):
        __tablename__ = "my_table"
        # ... other fields ...
"""

import logging
from collections.abc import Sequence
from datetime import timedelta
from enum import StrEnum
from typing import Any, Literal, Self

from sqlalchemy import String, and_
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql._typing import _ColumnExpressionOrStrLabelArgument

from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.utils.sqlalchemy import TypeWhereClause
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)


class LifecycleStatusEnum(StrEnum):
    """Status values for the temp lifecycle."""

    TEMP = "temp"
    ACTIVE = "active"
    # Held pending an external process (e.g. payment) completing — unlike TEMP, callers
    # should not assume a RESERVED object is safe to auto-delete just because it's stale;
    # only the process that created the hold knows when it's actually abandoned.
    RESERVED = "reserved"


class WithTempLifecycleMixin(WithTenantBaseDBModel):
    """
    Mixin that adds temporary lifecycle management to a model.

    Models using this mixin will have a status field that defaults to "temp".
    Temp objects are excluded from normal queries and can be cleaned up
    automatically if not finalized within a certain time period.
    """

    __abstract__ = True

    lifecycle_status: Mapped[LifecycleStatusEnum] = mapped_column(
        String, nullable=False, default=LifecycleStatusEnum.TEMP, index=True
    )

    def is_temp(self) -> bool:
        """Check if this object is in temp status."""
        return self.lifecycle_status == LifecycleStatusEnum.TEMP

    def is_active(self) -> bool:
        """Check if this object is in active status."""
        return self.lifecycle_status == LifecycleStatusEnum.ACTIVE

    def is_reserved(self) -> bool:
        """Check if this object is held pending an external process completing."""
        return self.lifecycle_status == LifecycleStatusEnum.RESERVED

    async def finalize(self) -> None:
        """
        Finalize the object by transitioning it from temp to active status.

        This should be called when the object is ready to be used normally
        (e.g., when a form is submitted after file uploads).
        """
        if self.lifecycle_status == LifecycleStatusEnum.TEMP:
            self.lifecycle_status = LifecycleStatusEnum.ACTIVE
            await self.persist()
            logger.debug(f"Finalized {self.__class__.__name__} with uuid {self.uuid}")

    @classmethod
    async def cleanup_stale_temp_objects(cls, hours: int = 24) -> int:
        """
        Delete temp objects that haven't been updated in the specified number of hours.

        Args:
            hours: Number of hours after which temp objects are considered stale.
                   Defaults to 24 hours.

        Returns:
            Number of objects deleted.
        """
        cutoff_time = now_utc() - timedelta(hours=hours)

        # Find all stale temp objects
        stale_objects = await cls.get_list(
            where=(cls.lifecycle_status == LifecycleStatusEnum.TEMP) & (cls.updated_at < cutoff_time),
            tenant_uuid=None,
            include_temp=True,
        )

        count = len(stale_objects)
        for obj in stale_objects:
            logger.info(f"Deleting stale temp {cls.__name__} with uuid {obj.uuid}")
            await obj.delete()

        if count > 0:
            logger.info(f"Cleaned up {count} stale temp {cls.__name__} objects")

        return count

    @classmethod
    async def get_list(
        cls: type[Self],
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
        tenant_uuid: str | None = "",
        include_temp: bool = False,
    ) -> Sequence[Self]:
        """
        Override to exclude temp objects by default.

        Args:
            where: The where clause to filter the query.
            order_by: The order_by clause for the query.
            tenant_uuid: The tenant UUID to filter by.
            include_temp: If True, include temp objects in the results.
        """

        # Add lifecycle_status filter unless explicitly including temp objects
        if not include_temp:
            lifecycle_filter = cls.lifecycle_status == LifecycleStatusEnum.ACTIVE
            where = and_(where, lifecycle_filter) if where is not None else lifecycle_filter

        return await super().get_list(where=where, order_by=order_by, tenant_uuid=tenant_uuid)

    @classmethod
    async def get_paginated_list(
        cls,
        page_size: int,
        page: int,
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
        tenant_uuid: str | None = "",
        include_temp: bool = False,
    ) -> tuple[Sequence[Self], int]:
        """
        Override to exclude temp objects by default.

        Args:
            page_size: Number of items per page.
            page: Page number (0-indexed).
            where: The where clause to filter the query.
            order_by: The order_by clause for the query.
            tenant_uuid: The tenant UUID to filter by.
            include_temp: If True, include temp objects in the results.
        """

        # Add lifecycle_status filter unless explicitly including temp objects
        if not include_temp:
            lifecycle_filter = cls.lifecycle_status == LifecycleStatusEnum.ACTIVE
            where = and_(where, lifecycle_filter) if where is not None else lifecycle_filter

        return await super().get_paginated_list(
            page_size=page_size, page=page, where=where, order_by=order_by, tenant_uuid=tenant_uuid
        )
