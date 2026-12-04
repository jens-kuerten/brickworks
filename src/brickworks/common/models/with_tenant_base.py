from collections.abc import Sequence
from typing import Any, Literal, Self

from sqlalchemy import ForeignKey, and_
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql._typing import _ColumnExpressionOrStrLabelArgument

from brickworks.core.models.base_dbmodel import BaseDBModel
from brickworks.utils.sqlalchemy import TypeWhereClause


class WithTenantBaseDBModel(BaseDBModel):
    """A base db model class that adds tenant-related functionality to models."""

    __abstract__ = True

    tenant_uuid: Mapped[str] = mapped_column(ForeignKey("bw_tenants.uuid", ondelete="CASCADE"), nullable=False)

    @classmethod
    async def get_by_uuid(cls, uuid: str) -> Self | None:
        return await cls.get_one_or_none(where=(cls.uuid == uuid), tenant_uuid=None)

    @classmethod
    async def get_one_or_none(
        cls,
        where: TypeWhereClause | None = None,
        tenant_uuid: str | None = "",
    ) -> Self | None:
        """
        Get a single instance matching the where clause and tenant UUID, or None if not found.
        Args:
            where (TypeWhereClause | None): The where clause to filter the query.
            tenant_uuid (str | None): The tenant UUID to filter by. If None, no tenant filtering is applied.
        """
        if tenant_uuid == "":
            raise ValueError("tenant_uuid must be provided or explicitly set to None.")

        if tenant_uuid is not None:
            # Ensure the query is filtered by tenant_uuid unless tenant_uuid is explicitly set to None
            where = and_(where, cls.tenant_uuid == tenant_uuid) if where is not None else cls.tenant_uuid == tenant_uuid

        return await super().get_one_or_none(where=where)

    @classmethod
    async def get_list(
        cls: type[Self],
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
        tenant_uuid: str | None = "",
    ) -> Sequence[Self]:
        if tenant_uuid == "":
            raise ValueError("tenant_uuid must be provided or explicitly set to None.")

        if tenant_uuid is not None:
            # Ensure the query is filtered by tenant_uuid unless tenant_uuid is explicitly set to None
            where = and_(where, cls.tenant_uuid == tenant_uuid) if where is not None else cls.tenant_uuid == tenant_uuid
        return await super().get_list(
            where=where,
            order_by=order_by,
        )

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
    ) -> tuple[Sequence[Self], int]:
        if tenant_uuid == "":
            raise ValueError("tenant_uuid must be provided or explicitly set to None.")

        if tenant_uuid is not None:
            # Ensure the query is filtered by tenant_uuid unless tenant_uuid is explicitly set to None
            where = and_(where, cls.tenant_uuid == tenant_uuid) if where is not None else cls.tenant_uuid == tenant_uuid
        return await super().get_paginated_list(
            page_size=page_size,
            page=page,
            where=where,
            order_by=order_by,
        )
