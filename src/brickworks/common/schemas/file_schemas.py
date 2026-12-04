from datetime import datetime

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
    public_url: str


class ListFilesResponse(PaginatedResponse[FileResponse]):
    pass
