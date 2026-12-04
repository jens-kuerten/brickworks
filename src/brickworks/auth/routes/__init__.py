from fastapi import APIRouter

from .auth_router import auth_router
from .family_invitation_router import family_invitation_router
from .oidc_router import oidc_router

router = APIRouter()

router.include_router(oidc_router)
router.include_router(auth_router)
router.include_router(family_invitation_router)
