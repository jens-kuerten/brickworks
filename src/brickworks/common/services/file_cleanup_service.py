import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from brickworks.common.models.file_model import FileModel, get_models_with_files_mixin, get_parent_model
from brickworks.core import cron, db
from brickworks.core.signals import TimeChangedContext
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)

# Files younger than this are never considered, even if unreferenced - this avoids deleting
# an upload that's mid-flight or just hasn't been saved into its parent's content yet.
MIN_AGE = timedelta(hours=1)
INTERVAL = timedelta(hours=1)
TIMEOUT = timedelta(seconds=60)


async def _files_created_since(window_start: datetime | None) -> list[FileModel]:
    where = (
        FileModel.content_field.is_not(None)
        & (FileModel.finalized == True)  # noqa: E712
        & (FileModel.created_at < now_utc() - MIN_AGE)
    )
    if window_start is not None:
        where = where & (FileModel.created_at > window_start)
    return list(await FileModel.get_list(where=where, tenant_uuid=None))


async def _files_with_updated_parents(window_start: datetime) -> list[FileModel]:
    """
    Files whose parent's `updated_at` moved past `window_start` - catches a save that removed
    a reference to an old file, which `_files_created_since` alone would never see again.
    Requires one join per WithFilesMixin model class since FileModel's parent link is a plain
    polymorphic (parent_object_type, parent_object_uuid) pair, not a real foreign key.
    """
    files: list[FileModel] = []
    for model_cls in get_models_with_files_mixin():
        query = (
            select(FileModel)
            .join(model_cls, FileModel.parent_object_uuid == model_cls.uuid)
            .where(
                (FileModel.parent_object_type == model_cls.get_parent_object_type())
                & FileModel.content_field.is_not(None)
                & (FileModel.finalized == True)  # noqa: E712
                & (FileModel.created_at < now_utc() - MIN_AGE)
                & (model_cls.updated_at > window_start)
            )
        )
        result = await db.session.execute(query)
        files.extend(result.unique().scalars().all())
    return files


@cron(INTERVAL, timeout=TIMEOUT)
async def cleanup_orphaned_content_files(ctx: TimeChangedContext) -> None:
    """
    Deletes content-tagged files (FileModel.content_field set) that are no longer referenced
    (by S3 key substring) in their parent's content field - works for every WithFilesMixin
    model with no per-model code, driven entirely off FileModel rows.

    Incremental: only re-checks files created, or whose parent was updated, since the last
    successful run - widened by this job's own TIMEOUT (a run's last successful check could
    be up to one full run-length old by the time it's recorded) and MIN_AGE (a file too young
    to check on one run must still be caught once it ages past MIN_AGE, even if its parent
    never changes again). On the very first run (no previous successful run), scans
    everything. See tdocs/backend/endpoint-implementation-patterns.md for the full reasoning.

    Deliberately lets unexpected exceptions propagate (failing the whole run, which retries
    next tick without advancing the window) rather than catching broadly - only failures that
    a retry can never fix (missing parent model/object, bad field name) are logged and
    skipped, since content_field is validated at file-creation time and shouldn't normally
    produce those.
    """
    window_start = ctx.dt_utc_before - TIMEOUT - MIN_AGE if ctx.dt_utc_before else None

    candidates = {file.uuid: file for file in await _files_created_since(window_start)}
    if window_start is not None:
        for file in await _files_with_updated_parents(window_start):
            candidates[file.uuid] = file

    groups: dict[tuple[str, str, str], list[FileModel]] = {}
    for file in candidates.values():
        assert file.content_field is not None  # guaranteed by the .is_not(None) filter above
        key = (file.parent_object_type, file.parent_object_uuid, file.content_field)
        groups.setdefault(key, []).append(file)

    deleted_count = 0
    for (parent_object_type, parent_object_uuid, content_field), group_files in groups.items():
        model_cls = get_parent_model(parent_object_type)
        if not model_cls:
            logger.warning(f"No parent model found for type {parent_object_type!r}, skipping cleanup")
            continue
        parent = await model_cls.get_by_uuid(parent_object_uuid)
        if not parent:
            logger.warning(f"Parent {parent_object_type}/{parent_object_uuid} not found, skipping cleanup")
            continue
        if not hasattr(parent, content_field):
            logger.warning(
                f"Parent {parent_object_type}/{parent_object_uuid} has no field {content_field!r}, skipping cleanup"
            )
            continue

        content_value = getattr(parent, content_field)
        for file in group_files:
            if file.key not in content_value:
                await file.delete()
                deleted_count += 1

    if deleted_count > 0:
        logger.info(f"Cleaned up {deleted_count} orphaned content files")
