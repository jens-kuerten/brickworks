from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal, Self, TypeVar, cast
from uuid import uuid4

from sqlalchemy import DateTime, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column
from sqlalchemy.sql._typing import _ColumnExpressionOrStrLabelArgument

from brickworks.core import db
from brickworks.utils.sqlalchemy import TypeWhereClause
from brickworks.utils.timeutils import now_utc

BaseDBModelType = TypeVar("BaseDBModelType", bound="BaseDBModel")  # pylint: disable=invalid-name


class Base(AsyncAttrs, DeclarativeBase):
    """
    Base class for all SQLAlchemy declarative models in the project.
    """

    pass


class BaseDBModel(MappedAsDataclass, Base, kw_only=True):
    """
    Base class for all SQLAlchemy declarative models in the project that
    should be represented as dataclasses.
    """

    __abstract__ = True

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default_factory=now_utc, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default_factory=now_utc, onupdate=now_utc)

    uuid: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default_factory=lambda: str(uuid4()),
        index=True,
    )

    async def persist(self) -> Self:
        """
        Persist the current model instance to the database.
        """
        db.session.add(self)
        await db.session.flush()
        return self

    async def delete(self) -> None:
        """
        Delete the current model instance from the database.
        """
        await db.session.delete(self)
        await db.session.flush()

    @classmethod
    async def get_by_uuid(cls: type[BaseDBModelType], uuid: str) -> BaseDBModelType | None:
        return await cls.get_one_or_none(where=(cls.uuid == uuid))

    @classmethod
    async def get_one_or_none(
        cls: type[BaseDBModelType],
        where: TypeWhereClause | None = None,
    ) -> BaseDBModelType | None:
        query = select(cls)

        if where is not None:
            query = query.where(where)
        result = await db.session.execute(query)
        return result.unique().scalars().one_or_none()

    @classmethod
    async def get_list(
        cls: type[BaseDBModelType],
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
    ) -> Sequence[BaseDBModelType]:
        return (
            await cls._get_list_common(
                where=where,
                order_by=order_by,
                page_size=-1,  # No pagination by default
                page=0,  # Default to first page
            )
        )[0]

    @classmethod
    async def get_paginated_list(
        cls: type[BaseDBModelType],
        page_size: int,
        page: int,
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
    ) -> tuple[Sequence[BaseDBModelType], int]:
        return await cls._get_list_common(
            where=where,
            order_by=order_by,
            page_size=page_size,
            page=page,
        )

    @classmethod
    async def _get_list_common(
        cls: type[BaseDBModelType],
        where: TypeWhereClause | None = None,
        order_by: Literal[None]
        | _ColumnExpressionOrStrLabelArgument[Any]
        | list[_ColumnExpressionOrStrLabelArgument[Any]] = None,
        page_size: int = -1,
        page: int = 0,
    ) -> tuple[Sequence[BaseDBModelType], int]:
        """
        Shared logic for paginated and non-paginated list queries.
        Returns a tuple: (items, total_count)
        """
        query = select(cls)

        if where is not None:
            query = query.where(where)
        # Count query
        count_query = select(func.count()).select_from(query.subquery())
        total = (await db.session.execute(count_query)).scalar_one()
        # Pagination and ordering
        if order_by is not None:
            query = query.order_by(
                *cast(list[_ColumnExpressionOrStrLabelArgument[Any]], order_by)
                if isinstance(order_by, list)
                else [order_by]
            )
        if page_size > 0:
            query = query.limit(page_size).offset((page) * page_size)
        result = await db.session.execute(query)
        items = result.unique().scalars().all()
        return items, total
