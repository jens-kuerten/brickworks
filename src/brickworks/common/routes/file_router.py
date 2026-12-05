from fastapi import APIRouter, Depends, HTTPException, status

from brickworks.common.dependencies.user import get_current_user
from brickworks.common.exceptions import ForbiddenException
from brickworks.common.models.file_model import FileModel, get_parent_model, is_valid_content_field
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_SUPERADMIN
from brickworks.common.schemas.file_schemas import (
    CreateFileRequest,
    CreateFileResponse,
    FileResponse,
    ListFilesResponse,
)
from brickworks.core.exceptions import NotFoundException

file_router = r = APIRouter()


async def _to_file_response(file_model: FileModel, user: UserModel, can_get: bool | None = None) -> FileResponse:
    """FileResponse with a presigned download_url if the file is finalized and the user may get it."""
    response = FileResponse.model_validate(file_model)
    if not file_model.finalized:
        return response
    if can_get is None:
        can_get = await file_model.get_parent_model_class().can_get(user, file_model)
    if can_get:
        response.download_url = await file_model.get_presigned_read_url()
    return response


@r.get("/by-uuid/{file_uuid}")
async def get_file_metadata(file_uuid: str, user: UserModel = Depends(get_current_user)) -> FileResponse:
    """
    Endpoint to get file metadata by UUID.
    """
    if await user.has_role(ROLE_SUPERADMIN.name):
        # superadmins can access files across tenants
        file_model = await FileModel.get_one_or_none(
            where=(FileModel.uuid == file_uuid),
            tenant_uuid=None,
        )
    else:
        file_model = await FileModel.get_one_or_none(
            where=(FileModel.uuid == file_uuid),
            tenant_uuid=user.tenant_uuid,
        )
    if not file_model:
        raise NotFoundException("File not found.")

    parent_model_class = get_parent_model(file_model.parent_object_type)
    if not parent_model_class:
        raise ValueError(f"No parent model found for type {file_model.parent_object_type}")

    can_get = await parent_model_class.can_get(user, file_model)
    if not can_get:
        raise ForbiddenException("User does not have permission to access this file.")

    return await _to_file_response(file_model, user, can_get=True)


@r.get("/by-parent/{parent_object_type}/{parent_object_uuid}")
async def get_files_by_parent(
    parent_object_type: str,
    parent_object_uuid: str,
    page: int = 0,
    page_size: int = 10,
    include_content_files: bool = False,
    user: UserModel = Depends(get_current_user),
) -> ListFilesResponse:
    """
    Endpoint to get all files by parent object UUID.

    By default, files tagged with a `content_field` (i.e. images embedded in a rich-text
    field, managed automatically by the editor) are excluded, since they aren't meant to be
    browsed/managed as attachments. Pass `include_content_files=True` to see them too.
    """
    parent_model_class = get_parent_model(parent_object_type)
    if not parent_model_class:
        raise ValueError(f"No parent model found for type {parent_object_type}")

    can_list = await parent_model_class.can_list(user, parent_object_uuid)
    if not can_list:
        raise ForbiddenException("User does not have permission to list files for this parent object")

    # superadmins can access files across tenants
    tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid

    where = (
        (FileModel.parent_object_type == parent_object_type)
        & (FileModel.parent_object_uuid == parent_object_uuid)
        & (FileModel.finalized == True)
    )
    if not include_content_files:
        where = where & (FileModel.content_field.is_(None))

    files, total = await FileModel.get_paginated_list(
        page=page,
        page_size=page_size,
        where=where,
        tenant_uuid=tenant_uuid,
    )
    # can_list allows seeing the files, the download URL additionally needs can_get per file
    return ListFilesResponse(
        items=[await _to_file_response(file, user) for file in files], total=total, page=page, page_size=page_size
    )


@r.post("/")
async def create_file(request: CreateFileRequest, user: UserModel = Depends(get_current_user)) -> CreateFileResponse:
    """
    Endpoint to create a new file and get a presigned upload URL.
    """
    parent_model_class = get_parent_model(request.parent_object_type)
    if not parent_model_class:
        raise ValueError(f"No parent model found for type {request.parent_object_type}")

    if request.content_field is not None and not is_valid_content_field(parent_model_class, request.content_field):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid content_field: {request.content_field!r}",
        )

    # superadmins can access parent objects across tenants
    tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
    # we fetch the parent object to get the tenant_uuid for the file, in case of superadmins
    # (otherwise we would use user's tenant_uuid)
    parent_object = await parent_model_class.get_one_or_none(
        where=(parent_model_class.uuid == request.parent_object_uuid),
        tenant_uuid=tenant_uuid,
    )
    if not parent_object:
        raise ForbiddenException("Parent object not found or user does not have permission to access it.")

    file_model = await FileModel.create(
        parent_object_type=request.parent_object_type,
        parent_object_uuid=request.parent_object_uuid,
        file_name=request.filename,
        content_type=request.content_type,
        size_in_bytes=request.size_in_bytes,
        created_by_user_uuid=user.uuid,
        tenant_uuid=parent_object.tenant_uuid,
        file_metadata=request.file_metadata,
        content_field=request.content_field,
    )

    # we need the file object to check permissions, so we create it before checking
    # if the check fails the transaction rollbacks and the file is not created
    can_upload = await parent_model_class.can_upload(user, file_model)
    if not can_upload:
        raise ForbiddenException("User does not have permission to upload to this parent object")

    upload_url = await file_model.get_presigned_write_url()
    return CreateFileResponse(upload_url=upload_url, file_uuid=file_model.uuid)


@r.post("/{file_uuid}/finalize")
async def finalize_file(file_uuid: str, user: UserModel = Depends(get_current_user)) -> FileResponse:
    """
    Endpoint to finalize a file after upload.
    Only the user who created the file can finalize it.
    """

    # superadmins can access files across tenants
    tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
    file_model = await FileModel.get_one_or_none(
        where=(FileModel.uuid == file_uuid),
        tenant_uuid=tenant_uuid,
    )
    if not file_model:
        raise ForbiddenException("File not found or user does not have permission to finalize this file.")

    if not file_model.created_by_user_uuid == user.uuid:
        raise ForbiddenException("File not found or user does not have permission to finalize this file.")

    await file_model.finalize()
    return await _to_file_response(file_model, user)


@r.delete("/{file_uuid}")
async def delete_file(file_uuid: str, user: UserModel = Depends(get_current_user)) -> dict[str, str]:
    """
    Endpoint to delete a file.
    """
    # superadmins can access files across tenants
    tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
    file_model = await FileModel.get_one_or_none(
        where=(FileModel.uuid == file_uuid),
        tenant_uuid=tenant_uuid,
    )
    if not file_model:
        raise ForbiddenException("File not found or user does not have permission to delete this file.")

    parent_model_class = get_parent_model(file_model.parent_object_type)
    if not parent_model_class:
        raise ValueError(f"No parent model found for type {file_model.parent_object_type}")

    can_delete = await parent_model_class.can_delete(user, file_model)
    if not can_delete:
        raise ForbiddenException("File not found or user does not have permission to delete this file.")

    await file_model.delete()
    return {"detail": "File deleted"}
