from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

from brickworks.common.schemas.configuration_schema import ConfigurationSchemaListResponse, ConfigurationUpdateRequest
from brickworks.common.schemas.file_schemas import CreateFileRequest, CreateFileResponse, ListFilesResponse
from brickworks.common.services.role_service import RoleService
from tests.brickworks.common.util import create_test_tenant, create_testuser, get_auth_headers


async def test_update_company_logo_configuration(client: AsyncClient) -> None:
    """
    Test updating the company logo configuration.
    This also tests the file upload and association with the configuration.
    """
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)

    # assign admin role to user, so they can update configurations
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name="admin")

    auth_headers = await get_auth_headers(user)
    headers = {"origin": "https://example.com"}
    headers.update(auth_headers)
    # read the configuration (should be default)
    response = await client.get("/common/configurations/", headers=headers)
    assert response.status_code == 200
    configurations = ConfigurationSchemaListResponse.model_validate(response.json()).configurations
    logo_config = next((c for c in configurations.values() if c.key == "bw_logo"), None)
    assert logo_config is not None

    # upload a file to use as logo
    payload = CreateFileRequest(
        filename="test.txt",
        content_type="text/plain",
        parent_object_type="bw_configurations",
        parent_object_uuid=logo_config.uuid,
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
        f"/common/files/by-parent/bw_configurations/{logo_config.uuid}",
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
        f"/common/files/by-parent/bw_configurations/{logo_config.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    list_data = ListFilesResponse.model_validate(response.json())
    assert list_data.total == 1
    assert len(list_data.items) == 1

    # upload a second file and finalize it
    payload = CreateFileRequest(
        filename="test2.txt",
        content_type="text/plain",
        parent_object_type="bw_configurations",
        parent_object_uuid=logo_config.uuid,
        size_in_bytes=5678,
    ).model_dump()
    response = await client.post("/common/files/", json=payload, headers=auth_headers)
    assert response.status_code == 200
    create_data = CreateFileResponse.model_validate(response.json())
    assert create_data.file_uuid is not None
    assert create_data.upload_url is not None

    # finalize the file
    # Mock get_size_from_storage since we don't have minio during tests
    with patch(
        "brickworks.common.models.file_model.FileModel.get_size_from_storage", new_callable=AsyncMock
    ) as mock_get_size:
        mock_get_size.return_value = 5678  # Return the expected file size
        response = await client.post(f"/common/files/{create_data.file_uuid}/finalize", headers=auth_headers)
        assert response.status_code == 200

    # list files of parent
    response = await client.get(
        f"/common/files/by-parent/bw_configurations/{logo_config.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    list_data = ListFilesResponse.model_validate(response.json())
    assert list_data.total == 2

    # update the configuration to the new file
    payload = ConfigurationUpdateRequest(value=create_data.file_uuid).model_dump()
    with patch(
        "brickworks.common.models.file_model.minio_client.remove_object", new_callable=AsyncMock
    ) as mock_remove_object:
        mock_remove_object.return_value = None  # Mock successful deletion
        response = await client.post(f"/common/configurations/{logo_config.key}", json=payload, headers=auth_headers)
        assert response.status_code == 200

    # read the configuration again (should point to new file)
    response = await client.get("/common/configurations/", headers=headers)
    assert response.status_code == 200
    configurations = ConfigurationSchemaListResponse.model_validate(response.json()).configurations
    logo_config = next((c for c in configurations.values() if c.key == "bw_logo"), None)
    assert logo_config is not None
    assert logo_config.file_url is not None
    assert "/public" in logo_config.file_url
    assert logo_config.value == create_data.file_uuid

    # list files of parent (should only have the new file)
    response = await client.get(
        f"/common/files/by-parent/bw_configurations/{logo_config.uuid}",
        headers=auth_headers,
    )
    assert response.status_code == 200
    list_data = ListFilesResponse.model_validate(response.json())
    assert list_data.total == 1
    assert list_data.items[0].uuid == create_data.file_uuid

    # delete the file
    with patch(
        "brickworks.common.models.file_model.minio_client.remove_object", new_callable=AsyncMock
    ) as mock_remove_object:
        mock_remove_object.return_value = None  # Mock successful deletion
        response = await client.delete(f"/common/files/{create_data.file_uuid}", headers=auth_headers)
        assert response.status_code == 403  # cannot delete because it's set as configuration value

        # update the configuration to remove the file
        payload = ConfigurationUpdateRequest(value="").model_dump()
        response = await client.post(f"/common/configurations/{logo_config.key}", json=payload, headers=auth_headers)
        assert response.status_code == 200
