import io
import logging
from collections.abc import Sequence
from datetime import timedelta
from functools import cache
from uuid import uuid4

from miniopy_async.api import Minio
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.env import settings
from brickworks.common.models.user_model import UserModel
from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.core import db
from brickworks.utils.sqlalchemy import get_all_subclasses

logger = logging.getLogger(__name__)

minio_client = Minio(
    settings.S3_HOST,
    access_key=settings.S3_ACCESS_KEY,
    secret_key=settings.S3_SECRET_KEY,
    secure=settings.S3_TLS,
)


class WithFilesMixin(WithTenantBaseDBModel):
    __abstract__ = True

    @classmethod
    async def can_upload(cls, user: UserModel, file_model: "FileModel") -> bool:
        """
        Called to check if a user can upload a file.
        """
        raise NotImplementedError()

    @classmethod
    async def can_delete(cls, user: UserModel, file_model: "FileModel") -> bool:
        """
        Called to check if a user can delete a file.
        """
        raise NotImplementedError()

    @classmethod
    async def can_list(cls, user: UserModel, parent_object_uuid: str) -> bool:
        """
        Called to check if a user can list files.
        """
        raise NotImplementedError()

    @classmethod
    async def can_get(cls, user: UserModel, file_model: "FileModel") -> bool:
        """
        Called to check if a user can get/download a file.
        """
        raise NotImplementedError()

    @classmethod
    async def on_finalized(cls, file_model: "FileModel") -> None:
        """
        Called after a file has been finalized.
        """
        pass

    @classmethod
    async def on_deleted(cls, file_model: "FileModel") -> None:
        """
        Called after a file has been deleted.
        """
        pass

    @classmethod
    def get_parent_object_type(cls) -> str:
        """
        Get the type of the parent object for this file model.
        By default, this is the table name, but you can override this method to provide a custom type.
        Just keep in mind that this is used for associating files with their parent objects and thus should
        never be changed lightly.
        """
        return cls.__tablename__

    async def delete(self) -> None:
        # Delete all files associated with this parent object
        files = await FileModel.get_list(
            where=(FileModel.parent_object_type == self.get_parent_object_type())
            & (FileModel.parent_object_uuid == self.uuid),
            tenant_uuid=self.tenant_uuid,
        )
        for file in files:
            await file.delete()
        await super().delete()

    async def get_files(self) -> Sequence["FileModel"]:
        """
        Get all files associated with this parent object.
        """
        files = await FileModel.get_list(
            where=(FileModel.parent_object_type == self.get_parent_object_type())
            & (FileModel.parent_object_uuid == self.uuid),
            tenant_uuid=self.tenant_uuid,
        )
        return files


@cache
def get_models_with_files_mixin() -> set[type[WithFilesMixin]]:
    all_subclasses = get_all_subclasses(WithFilesMixin)
    return {cls for cls in all_subclasses if cls.__tablename__}


def get_parent_model(parent_object_type: str) -> type[WithFilesMixin] | None:
    model_classes = get_models_with_files_mixin()
    for model_class in model_classes:
        if model_class.get_parent_object_type() == parent_object_type:
            return model_class
    return None


def is_valid_content_field(model_cls: type[WithFilesMixin], field_name: str) -> bool:
    """
    True if `field_name` is an actual string column on `model_cls`. Used to validate
    FileModel.content_field at creation time, so a typo'd or made-up field name can't make
    it into the database - the cleanup sweep in file_cleanup_service.py trusts this value
    to be a real, readable column on the parent.
    """
    column = sa_inspect(model_cls).columns.get(field_name)
    return column is not None and isinstance(column.type, String)


class FileModel(WithTenantBaseDBModel):
    __tablename__ = "bw_files"
    key: Mapped[str] = mapped_column(String, unique=True, nullable=False, doc="Key of the file in S3 storage.")

    parent_object_type: Mapped[str] = mapped_column(String, nullable=False)
    parent_object_uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)

    file_name: Mapped[str] = mapped_column(String, nullable=False)
    content_type: Mapped[str] = mapped_column(String, nullable=False)
    size_in_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"))

    file_metadata: Mapped[dict[str, str] | None] = mapped_column(JSONB, default=None, nullable=True)

    finalized: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    content_field: Mapped[str | None] = mapped_column(
        String,
        default=None,
        nullable=True,
        doc="Name of the JSON content column on the parent model this file is embedded in "
        "(e.g. 'content'). Null for standalone attachments not referenced from rich-text JSON.",
    )

    @classmethod
    async def create(
        cls,
        parent_object_type: str,
        parent_object_uuid: str,
        file_name: str,
        content_type: str,
        size_in_bytes: int,
        created_by_user_uuid: str,
        tenant_uuid: str,
        file_metadata: dict[str, str] | None = None,
        content_field: str | None = None,
    ) -> "FileModel":
        """
        Create a new file model instance.
        """
        key = settings.S3_PUBLIC_KEY_PREFIX + str(uuid4())
        file_model = FileModel(
            key=key,
            parent_object_type=parent_object_type,
            parent_object_uuid=parent_object_uuid,
            file_name=file_name,
            content_type=content_type,
            size_in_bytes=size_in_bytes,
            created_by_user_uuid=created_by_user_uuid,
            tenant_uuid=tenant_uuid,
            file_metadata=file_metadata,
            content_field=content_field,
        )
        await file_model.persist()
        return file_model

    @classmethod
    async def create_from_bytes(
        cls,
        data: bytes,
        parent_object_type: str,
        parent_object_uuid: str,
        file_name: str,
        content_type: str,
        created_by_user_uuid: str,
        tenant_uuid: str,
        file_metadata: dict[str, str] | None = None,
    ) -> "FileModel":
        """
        Store a file the backend produced itself (e.g. a processed image) and finalize it right away.
        Permission checks are up to the caller. The parent's on_finalized is called as for uploads.
        """
        file_model = await cls.create(
            parent_object_type=parent_object_type,
            parent_object_uuid=parent_object_uuid,
            file_name=file_name,
            content_type=content_type,
            size_in_bytes=len(data),
            created_by_user_uuid=created_by_user_uuid,
            tenant_uuid=tenant_uuid,
            file_metadata=file_metadata,
        )
        await minio_client.put_object(
            settings.S3_BUCKET, file_model.key, io.BytesIO(data), len(data), content_type=content_type
        )
        # if the transaction fails after this point, the object stays in storage without a database record
        file_model.finalized = True
        await file_model.persist()
        await file_model.get_parent_model_class().on_finalized(file_model)
        return file_model

    @hybrid_property
    def public_url(self) -> str | None:
        """Permanent URL of the blob, only for public buckets (S3_PUBLIC_BUCKET_URL set); None otherwise."""
        if not settings.S3_PUBLIC_BUCKET_URL:
            return None
        return f"{settings.S3_PUBLIC_BUCKET_URL.rstrip('/')}/{self.key}"

    async def get_presigned_read_url(self, expires: timedelta | None = None) -> str:
        """
        Short-lived URL to download the blob, works with private buckets.
        Anyone who has the URL can download the file until it expires: only hand it to users who passed can_get
        (or to a trusted service, e.g. an OCR API).
        """
        return await minio_client.presigned_get_object(
            settings.S3_BUCKET,
            self.key,
            expires=expires or timedelta(seconds=settings.S3_DOWNLOAD_URL_EXPIRY_SECONDS),
        )

    async def read_bytes(self) -> bytes:
        """Download the blob (for processing in the backend)."""
        response = await minio_client.get_object(settings.S3_BUCKET, self.key)
        try:
            return await response.read()
        finally:
            response.release()

    async def get_presigned_write_url(self) -> str:
        """Get a presigned URL for uploading the blob to S3 storage."""
        return await minio_client.presigned_put_object(settings.S3_BUCKET, self.key)

    async def get_size_from_storage(self) -> int | None:
        """Get the size of the blob from S3 storage."""
        stat_result = await minio_client.stat_object(settings.S3_BUCKET, self.key)
        return stat_result.size

    async def finalize(self) -> None:
        size_in_storage = await self.get_size_from_storage()
        if not size_in_storage:
            raise ValueError("Uploaded file not found in storage.")

        if size_in_storage > self.size_in_bytes:
            # the file in storage is not allowed to be larger than the initially declared size
            # because otherwise this could be used to bypass size limits
            await minio_client.remove_object(settings.S3_BUCKET, self.key)
            raise ValueError("Uploaded file size does not match expected size.")

        # update the size to the actual size in storage
        self.size_in_bytes = size_in_storage
        self.finalized = True
        await self.persist()

        # Notify the parent model
        parent_model = self.get_parent_model_class()
        await parent_model.on_finalized(self)

    async def delete(self) -> None:
        # Remove the file from S3 only after the transaction is committed,
        # otherwise we might delete the file but not the database record
        db.add_post_commit_callback(lambda: minio_client.remove_object(settings.S3_BUCKET, self.key))
        await super().delete()

        # Notify the parent model
        parent_model = get_parent_model(self.parent_object_type)
        if parent_model:
            await parent_model.on_deleted(self)
        else:
            # this should not happen, but log a warning just in case
            # we delete the file anyway - maybe the parent model class doesn't exist anymore
            logger.warning(f"No parent model found for type {self.parent_object_type} during file deletion.")

    def get_parent_model_class(self) -> type[WithFilesMixin]:
        parent_model = get_parent_model(self.parent_object_type)
        if not parent_model:
            raise ValueError(f"No parent model found for type {self.parent_object_type}")
        return parent_model
