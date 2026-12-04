from fastapi import APIRouter

from .configuration_router import configuration_router
from .family_router import family_router
from .file_router import file_router
from .tenant_router import tenant_router
from .user_router import user_router

router = APIRouter(prefix="/common")
router.include_router(file_router, prefix="/files", tags=["files"])
router.include_router(configuration_router, prefix="/configurations", tags=["configurations"])
router.include_router(user_router, prefix="/users", tags=["users"])
router.include_router(tenant_router, prefix="/tenants", tags=["tenants"])
router.include_router(family_router, prefix="/family", tags=["family"])
