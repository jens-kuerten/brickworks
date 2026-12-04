from typing import Any

from brickworks.auth.env import settings
from brickworks.auth.models.account_model import AccountModel
from brickworks.auth.oidc.schemas import OIDCUserInfo
from brickworks.common.models.user_model import UserModel

from .base_provider import OIDCProviderBase


class GoogleProvider(OIDCProviderBase):
    name = "google"
    discovery_url = "https://accounts.google.com/.well-known/openid-configuration"
    client_kwargs = {"scope": "openid email profile"}

    async def create_user_from_userinfo(self, userinfo: dict[str, Any], tenant_uuid: str) -> UserModel:
        oidc_userinfo = OIDCUserInfo.model_validate(userinfo)
        user = await UserModel.create(
            email=str(oidc_userinfo.email),
            given_name=oidc_userinfo.given_name or "",
            family_name=oidc_userinfo.family_name or "",
            name=oidc_userinfo.name,
            email_verified=oidc_userinfo.email_verified or False,
            phone_number=oidc_userinfo.phone_number or "",
            phone_number_verified=oidc_userinfo.phone_number_verified or False,
            locale=oidc_userinfo.locale or settings.USER_DEFAULT_LOCALE,
            tenant_uuid=tenant_uuid,
        )
        return user

    async def create_account_from_userinfo(
        self, user: UserModel, id_token: dict[str, Any], tenant_uuid: str
    ) -> AccountModel:
        userinfo = id_token.get("userinfo")
        if not userinfo:
            raise ValueError("Userinfo not found in id_token.")
        oidc_userinfo = OIDCUserInfo.model_validate(userinfo)
        account = await AccountModel.create(
            user_uuid=user.uuid,
            provider=self.name,
            provider_account_uuid=str(oidc_userinfo.sub),
            tenant_uuid=tenant_uuid,
        )
        return account
