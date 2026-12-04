from httpx import AsyncClient

from brickworks.common.models.configuration_model import ConfigurationModel
from brickworks.core.database_session import db
from tests.brickworks.common.test_files import create_test_tenant


async def test_nested_transaction_rollback(client: AsyncClient) -> None:
    """
    Test that nested transactions can be rolled back without affecting the outer transaction.
    """
    # we don't have any models in brickworks.core, so we use ConfigurationModel from common
    tenant_uuid = await create_test_tenant()
    model_before = await ConfigurationModel(
        key="Before", value="Before nested transaction.", tenant_uuid=tenant_uuid
    ).persist()
    try:
        async with db():
            model_during = await ConfigurationModel(
                key="During", value="During nested transaction.", tenant_uuid=tenant_uuid
            ).persist()
            try:
                async with db():
                    await ConfigurationModel(
                        key="Nested", value="This will be rolled back.", tenant_uuid=tenant_uuid
                    ).persist()
                    raise ValueError("Trigger rollback of nested transaction")
            except ValueError:
                pass
            assert await ConfigurationModel.get_by_uuid(model_during.uuid) is not None
            assert (
                await ConfigurationModel.get_one_or_none(
                    where=ConfigurationModel.key == "Nested", tenant_uuid=tenant_uuid
                )
                is None
            )
            raise ValueError("Trigger rollback of outer transaction")
    except ValueError:
        pass
    assert await ConfigurationModel.get_by_uuid(model_before.uuid) is not None
    assert (
        await ConfigurationModel.get_one_or_none(where=ConfigurationModel.key == "During", tenant_uuid=tenant_uuid)
        is None
    )
    assert (
        await ConfigurationModel.get_one_or_none(where=ConfigurationModel.key == "Nested", tenant_uuid=tenant_uuid)
        is None
    )
