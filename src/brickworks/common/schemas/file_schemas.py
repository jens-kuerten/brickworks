from datetime import datetime

from pydantic import Field

from brickworks.core.schemas.base_schema import BaseSchema, PaginatedResponse


class CreateFileRequest(BaseSchema):
    filename: str
    content_type: str
    parent_object_uuid: str
    parent_object_type: str
    size_in_bytes: int
    content_field: str | None = None
    file_metadata: dict[str, str] | None = None


class CreateFileResponse(BaseSchema):
    upload_url: str
    file_uuid: str


class FileResponse(BaseSchema):
    uuid: str
    file_name: str
    content_type: str
    size_in_bytes: int
    finalized: bool
    created_by_user_uuid: str
    parent_object_type: str
    parent_object_uuid: str
    created_at: datetime
    updated_at: datetime
    file_metadata: dict[str, str] | None = None
    content_field: str | None = None
    public_url: str | None = Field(
        default=None, description="Permanent URL, only when the bucket is public (S3_PUBLIC_BUCKET_URL is set)."
    )
    download_url: str | None = Field(
        default=None,
        description="Short-lived presigned download URL (S3_DOWNLOAD_URL_EXPIRY_SECONDS). Only set for finalized "
        "files the requesting user may get (WithFilesMixin.can_get).",
    )


class ListFilesResponse(PaginatedResponse[FileResponse]):
    pass
