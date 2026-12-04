from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from brickworks.common.models.configuration_model import ConfigurationModel
from brickworks.common.models.file_model import FileModel
from brickworks.common.services.file_cleanup_service import MIN_AGE, cleanup_orphaned_content_files
from brickworks.core import db
from brickworks.core.signals import TimeChangedContext
from brickworks.utils.timeutils import now_utc
from tests.brickworks.common.util import create_test_tenant, create_testuser

OLD_ENOUGH = MIN_AGE + timedelta(hours=1)


async def _run_cleanup_expecting_deletes(ctx: TimeChangedContext) -> None:
    """
    cleanup_orphaned_content_files() doesn't call minio directly - FileModel.delete()
    registers the real S3 delete as a post-commit callback (db.add_post_commit_callback),
    which only actually runs later. For HTTP-driven tests, the `client` fixture's
    `clear_session` response hook drains that list synchronously per-request, so wrapping the
    request in `patch(...)` is enough. Here there's no HTTP request to trigger that hook, so
    the callback would otherwise fire during the db_session autouse fixture's teardown - after
    this function (and any `patch(...)` around it) has already returned. Draining explicitly,
    inside the mocked scope, is what test_files.py's HTTP-based tests get for free.
    """
    with patch("brickworks.common.models.file_model.minio_client.remove_object", new_callable=AsyncMock):
        await cleanup_orphaned_content_files(ctx)
        for callback in db.session_context.on_post_committed:
            await callback()
        db.session_context.on_post_committed.clear()


async def _create_content_file(
    parent: ConfigurationModel,
    user_uuid: str,
    created_at: datetime,
    content_field: str | None = "value",
) -> FileModel:
    file = await FileModel.create(
        parent_object_type=parent.get_parent_object_type(),
        parent_object_uuid=parent.uuid,
        file_name="test.png",
        content_type="image/png",
        size_in_bytes=100,
        created_by_user_uuid=user_uuid,
        tenant_uuid=parent.tenant_uuid,
        content_field=content_field,
    )
    file.finalized = True
    file.created_at = created_at
    await file.persist()
    return file


async def test_cleanup_deletes_unreferenced_content_file_on_first_run() -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    parent = await ConfigurationModel(key="test_key", value="no images here", tenant_uuid=tenant_uuid).persist()

    orphan = await _create_content_file(parent, user.uuid, now_utc() - OLD_ENOUGH)

    await _run_cleanup_expecting_deletes(TimeChangedContext(dt_utc=now_utc(), dt_utc_before=None))

    assert await FileModel.get_by_uuid(orphan.uuid) is None


async def test_cleanup_keeps_referenced_content_file() -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    parent = await ConfigurationModel(key="test_key", value="placeholder", tenant_uuid=tenant_uuid).persist()

    referenced = await _create_content_file(parent, user.uuid, now_utc() - OLD_ENOUGH)
    parent.value = f"<img src='{referenced.key}'>"
    await parent.persist()

    await cleanup_orphaned_content_files(TimeChangedContext(dt_utc=now_utc(), dt_utc_before=None))

    assert await FileModel.get_by_uuid(referenced.uuid) is not None


async def test_cleanup_ignores_plain_attachments() -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    parent = await ConfigurationModel(key="test_key", value="no images here", tenant_uuid=tenant_uuid).persist()

    # content_field=None -> a plain attachment, never referenced from `value`, must survive
    # even though its key isn't in the content field either
    attachment = await _create_content_file(parent, user.uuid, now_utc() - OLD_ENOUGH, content_field=None)

    await cleanup_orphaned_content_files(TimeChangedContext(dt_utc=now_utc(), dt_utc_before=None))

    assert await FileModel.get_by_uuid(attachment.uuid) is not None


async def test_cleanup_respects_min_age() -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    parent = await ConfigurationModel(key="test_key", value="no images here", tenant_uuid=tenant_uuid).persist()

    # unreferenced, but younger than MIN_AGE - must survive so an in-flight upload that
    # hasn't been saved into the content field yet doesn't get deleted out from under the user
    fresh_orphan = await _create_content_file(parent, user.uuid, now_utc() - timedelta(minutes=1))

    await cleanup_orphaned_content_files(TimeChangedContext(dt_utc=now_utc(), dt_utc_before=None))

    assert await FileModel.get_by_uuid(fresh_orphan.uuid) is not None


async def test_incremental_run_catches_reference_removed_via_parent_update() -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    parent = await ConfigurationModel(key="test_key", value="placeholder", tenant_uuid=tenant_uuid).persist()

    file = await _create_content_file(parent, user.uuid, now_utc() - OLD_ENOUGH)
    parent.value = f"<img src='{file.key}'>"
    await parent.persist()

    # simulate a previous successful run well in the past - file was referenced then, so it
    # would have survived that run
    old_run_time = now_utc() - timedelta(days=1)
    await cleanup_orphaned_content_files(TimeChangedContext(dt_utc=old_run_time, dt_utc_before=None))
    assert await FileModel.get_by_uuid(file.uuid) is not None

    # the reference is removed by a save (bumping parent.updated_at) after the old run, but
    # the file itself is untouched - only the "parent updated since window_start" join query
    # can find it, since it's neither newly created nor was its own row touched
    parent.value = "no images here anymore"
    await parent.persist()

    await _run_cleanup_expecting_deletes(TimeChangedContext(dt_utc=now_utc(), dt_utc_before=old_run_time))

    assert await FileModel.get_by_uuid(file.uuid) is None
