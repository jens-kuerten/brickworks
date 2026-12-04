from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

from brickworks.common.models import ConfigurationModel
from brickworks.common.schemas.file_schemas import CreateFileRequest, CreateFileResponse, ListFilesResponse
from brickworks.common.services.role_service import RoleService
from tests.brickworks.common.util import create_test_tenant, create_testuser, get_auth_headers


async def test_create_file_flow(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name="admin")
    auth_headers = await get_auth_headers(user)
    configuration_model = await ConfigurationModel(
        key="bw_logo", value="Parent for file tests", tenant_uuid=tenant_uuid
    ).persist()

    # create the file
    payload = CreateFileRequest(
        filename="test.txt",
        content_type="text/plain",
        parent_object_type="bw_configurations",
        parent_object_uuid=configuration_model.uuid,
        size_in_bytes=1234,
    ).model_dump()
    response = await client.post("/common/files/", json=payload, headers=auth_headers)
    assert response.status_code == 200
    create_data = CreateFileResponse.model_validate(response.json())
    assert create_data.file_uuid is not None
    assert create_data.upload_url is not None

    # get the file
    response = await client.get(
        f"/common/files/by-uuid/{create_data.file_uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200

    # list files of parent (should not show up because not finalized)
    response = await client.get(
        f"/common/files/by-parent/bw_configurations/{configuration_model.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    list_data = ListFilesResponse.model_validate(response.json())
    assert list_data.total == 0
    assert len(list_data.items) == 0

    # finalize the file
    # Mock get_size_from_storage since we don't have minio during tests
    with patch(
        "brickworks.common.models.file_model.FileModel.get_size_from_storage", new_callable=AsyncMock
    ) as mock_get_size:
        mock_get_size.return_value = 1234  # Return the expected file size
        response = await client.post(f"/common/files/{create_data.file_uuid}/finalize", headers=auth_headers)
        assert response.status_code == 200

    # list files of parent (should show up now)
    response = await client.get(
        f"/common/files/by-parent/bw_configurations/{configuration_model.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    list_data = ListFilesResponse.model_validate(response.json())
    assert list_data.total == 1
    assert len(list_data.items) == 1

    # delete the file
    with patch(
        "brickworks.common.models.file_model.minio_client.remove_object", new_callable=AsyncMock
    ) as mock_remove_object:
        mock_remove_object.return_value = None  # Mock successful deletion
        response = await client.delete(f"/common/files/{create_data.file_uuid}", headers=auth_headers)
        assert response.status_code == 200


async def test_create_file_rejects_invalid_content_field(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name="admin")
    auth_headers = await get_auth_headers(user)
    configuration_model = await ConfigurationModel(
        key="bw_logo", value="Parent for file tests", tenant_uuid=tenant_uuid
    ).persist()

    payload = CreateFileRequest(
        filename="test.png",
        content_type="image/png",
        parent_object_type="bw_configurations",
        parent_object_uuid=configuration_model.uuid,
        size_in_bytes=1234,
        content_field="not_a_real_column",
    ).model_dump()
    response = await client.post("/common/files/", json=payload, headers=auth_headers)
    assert response.status_code == 400

    # a real string column on the parent model is accepted
    payload["content_field"] = "value"
    response = await client.post("/common/files/", json=payload, headers=auth_headers)
    assert response.status_code == 200


async def test_create_file_stores_client_supplied_file_metadata(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name="admin")
    auth_headers = await get_auth_headers(user)
    configuration_model = await ConfigurationModel(
        key="bw_logo", value="Parent for file metadata tests", tenant_uuid=tenant_uuid
    ).persist()

    payload = CreateFileRequest(
        filename="test.txt",
        content_type="text/plain",
        parent_object_type="bw_configurations",
        parent_object_uuid=configuration_model.uuid,
        size_in_bytes=1234,
        file_metadata={"purpose": "answer"},
    ).model_dump()
    response = await client.post("/common/files/", json=payload, headers=auth_headers)
    assert response.status_code == 200
    file_uuid = CreateFileResponse.model_validate(response.json()).file_uuid

    with patch(
        "brickworks.common.models.file_model.FileModel.get_size_from_storage", new_callable=AsyncMock
    ) as mock_get_size:
        mock_get_size.return_value = 1234
        response = await client.post(f"/common/files/{file_uuid}/finalize", headers=auth_headers)
        assert response.status_code == 200

    response = await client.get(
        f"/common/files/by-parent/bw_configurations/{configuration_model.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    items = ListFilesResponse.model_validate(response.json()).items
    assert [item.file_metadata for item in items] == [{"purpose": "answer"}]
