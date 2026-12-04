from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.core import db
from brickworks.core.models.base_dbmodel import BaseDBModel
from brickworks.utils.timeutils import now_utc


class CronjobStatusEnum(StrEnum):
    """
    Enum for cronjob status.
    """

    FAILED = "FAILED"
    SUCCESS = "SUCCESS"
    TIMEOUT = "TIMEOUT"


class CronjobModel(BaseDBModel):
    """
    Model representing a cronjob in the system.
    """

    __tablename__ = "bw_cronjobs"

    fqpn: Mapped[str] = mapped_column(
        String, unique=True, nullable=False, index=True
    )  # fully qualified python name of the function
    last_successful_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    last_run_status: Mapped[CronjobStatusEnum] = mapped_column(String, nullable=True, default=None)

    @classmethod
    async def ensure_created(cls, job_id: str) -> None:
        # try to create the cronjob entry - on conflict do nothing
        query = (
            insert(CronjobModel)
            .values(fqpn=job_id, created_at=now_utc(), updated_at=now_utc(), uuid=str(uuid4()))
            .on_conflict_do_nothing()
        )
        await db.session.execute(query)
