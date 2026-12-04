from fastapi import APIRouter

from .email_connector_router import email_connector_router

email_router = APIRouter(prefix="/email")

email_router.include_router(email_connector_router)
