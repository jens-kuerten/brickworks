"""Private buckets: files are served through short-lived presigned download URLs, see FileResponse.download_url."""

from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from httpx import AsyncClient

from brickworks.common.env import settings
from brickworks.common.models import ConfigurationModel
from brickworks.common.models.file_model import FileModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.schemas.file_schemas import (
    CreateFileRequest,
    CreateFileResponse,
    FileResponse,
    ListFilesResponse,
)
from brickworks.common.services.role_service import RoleService
from tests.common.util import create_test_tenant, create_testuser, get_auth_headers


async def _admin_with_parent() -> tuple[UserModel, dict[str, str], ConfigurationModel]:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name="admin")
    parent = await ConfigurationModel(key="bw_logo", value="parent", tenant_uuid=tenant_uuid).persist()
    return user, await get_auth_headers(user), parent


async def _upload(client: AsyncClient, headers: dict[str, str], parent: ConfigurationModel, finalize: bool) -> str:
    payload = CreateFileRequest(
        filename="scan.jpg",
        content_type="image/jpeg",
        parent_object_type="bw_configurations",
        parent_object_uuid=parent.uuid,
        size_in_bytes=1234,
    ).model_dump()
    response = await client.post("/common/files/", json=payload, headers=headers)
    file_uuid = CreateFileResponse.model_validate(response.json()).file_uuid
    if finalize:
        with patch("brickworks.common.models.file_model.FileModel.get_size_from_storage", new_callable=AsyncMock) as m:
            m.return_value = 1234
            response = await client.post(f"/common/files/{file_uuid}/finalize", headers=headers)
        assert response.status_code == 200
        finalized = FileResponse.model_validate(response.json())
        assert finalized.download_url is not None
    return file_uuid


def _assert_presigned(url: str, key_fragment: str) -> None:
    parsed = urlparse(url)
    assert key_fragment in parsed.path
    if not settings.S3_ACCESS_KEY:
        return  # without credentials the client can't sign (anonymous URL)
    query = parse_qs(parsed.query)
    assert "X-Amz-Signature" in query
    assert query["X-Amz-Expires"] == [str(settings.S3_DOWNLOAD_URL_EXPIRY_SECONDS)]


async def test_finalized_file_has_download_url_and_no_public_url(client: AsyncClient) -> None:
    _user, headers, parent = await _admin_with_parent()
    file_uuid = await _upload(client, headers, parent, finalize=True)
    file_model = await FileModel.get_one_or_none(where=FileModel.uuid == file_uuid, tenant_uuid=None)
    assert file_model is not None

    response = await client.get(f"/common/files/by-uuid/{file_uuid}", headers=headers)
    data = FileResponse.model_validate(response.json())
    assert data.public_url is None  # no S3_PUBLIC_BUCKET_URL configured: private bucket
    assert data.download_url is not None
    _assert_presigned(data.download_url, file_model.key)

    response = await client.get(f"/common/files/by-parent/bw_configurations/{parent.uuid}", headers=headers)
    [item] = ListFilesResponse.model_validate(response.json()).items
    assert item.download_url is not None
    _assert_presigned(item.download_url, file_model.key)


async def test_unfinalized_file_has_no_download_url(client: AsyncClient) -> None:
    _user, headers, parent = await _admin_with_parent()
    file_uuid = await _upload(client, headers, parent, finalize=False)

    response = await client.get(f"/common/files/by-uuid/{file_uuid}", headers=headers)
    assert response.status_code == 200
    assert FileResponse.model_validate(response.json()).download_url is None


async def test_listing_without_can_get_has_no_download_url(client: AsyncClient) -> None:
    _user, headers, parent = await _admin_with_parent()
    await _upload(client, headers, parent, finalize=True)

    with patch.object(ConfigurationModel, "can_get", new=AsyncMock(return_value=False)):
        response = await client.get(f"/common/files/by-parent/bw_configurations/{parent.uuid}", headers=headers)
    [item] = ListFilesResponse.model_validate(response.json()).items
    assert item.download_url is None


async def test_public_url_when_bucket_is_public(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _user, headers, parent = await _admin_with_parent()
    file_uuid = await _upload(client, headers, parent, finalize=True)
    monkeypatch.setattr(settings, "S3_PUBLIC_BUCKET_URL", "https://cdn.example.com/bucket/")

    response = await client.get(f"/common/files/by-uuid/{file_uuid}", headers=headers)
    data = FileResponse.model_validate(response.json())
    assert data.public_url is not None
    assert data.public_url.startswith("https://cdn.example.com/bucket/")


# Round trip against a real S3 server (SeaweedFS in CI). Skipped when no S3 credentials are configured.
needs_s3 = pytest.mark.skipif(not settings.S3_ACCESS_KEY, reason="needs an S3 server (set S3_* env vars)")


@needs_s3
async def test_create_from_bytes_and_read_back() -> None:
    from brickworks.common.models.file_model import minio_client

    if not await minio_client.bucket_exists(settings.S3_BUCKET):
        await minio_client.make_bucket(settings.S3_BUCKET)
    user, _headers, parent = await _admin_with_parent()
    data = b"%PDF-1.7 processed scan"

    file_model = await FileModel.create_from_bytes(
        data,
        parent_object_type="bw_configurations",
        parent_object_uuid=parent.uuid,
        file_name="document.pdf",
        content_type="application/pdf",
        created_by_user_uuid=user.uuid,
        tenant_uuid=parent.tenant_uuid,
    )
    try:
        assert file_model.finalized
        assert file_model.size_in_bytes == len(data)
        assert await file_model.read_bytes() == data

        async with httpx.AsyncClient() as http:
            response = await http.get(await file_model.get_presigned_read_url())
            assert response.status_code == 200
            assert response.content == data
            # the bucket is private: the same object without a signature is refused
            response = await http.get((await file_model.get_presigned_read_url()).split("?")[0])
            assert response.status_code == 403
    finally:
        await minio_client.remove_object(settings.S3_BUCKET, file_model.key)
