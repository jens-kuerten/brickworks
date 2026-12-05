from abc import ABC, abstractmethod
from typing import Any

from authlib.integrations.base_client import OAuthError
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from sqlalchemy import and_

from brickworks.auth.models.account_model import AccountModel
from brickworks.auth.services.registration_service import RegistrationService
from brickworks.common.models.user_model import UserModel

authlib_oauth = OAuth()


class OIDCProviderBase(ABC):
    discovery_url: str
    client_kwargs: dict[str, Any]

    def __init__(self, name: str, client_id: str, client_secret: str) -> None:
        self.name = name
        self._client_id = client_id
        self._client_secret = client_secret

        self._client: StarletteOAuth2App = authlib_oauth.register(
            name=name,
            client_id=client_id,
            client_secret=client_secret,
            server_metadata_url=self.discovery_url,
            client_kwargs=self.client_kwargs,
        )
        if not self._client:
            raise ValueError(f"Failed to register OIDC client {name}.")

    @property
    def client(self) -> StarletteOAuth2App:
        if not self._client:
            raise ValueError("OIDC client is not initialized.")
        return self._client

    @abstractmethod
    async def create_user_from_userinfo(self, userinfo: dict[str, Any], tenant_uuid: str) -> UserModel:
        """
        Create a user from the userinfo dictionary returned by the OIDC provider.
        """
        pass

    @abstractmethod
    async def create_account_from_userinfo(
        self, user: UserModel, id_token: dict[str, Any], tenant_uuid: str
    ) -> AccountModel:
        """
        Create an account from the userinfo dictionary returned by the OIDC provider.
        """
        pass

    async def get_user_from_userinfo(self, userinfo: dict[str, Any], tenant_uuid: str) -> UserModel | None:
        sub = userinfo.get("sub")
        email = userinfo.get("email")
        if not sub or not email:
            raise OAuthError("Required userinfo fields sub and email are missing.")
        account = await AccountModel.get_one_or_none(
            where=(and_(AccountModel.provider_account_uuid == sub, AccountModel.provider == self.name)),
            tenant_uuid=tenant_uuid,
        )

        if account:
            user = await UserModel.get_by_uuid(account.user_uuid)
            if not user:
                raise ValueError("User not found for existing account. This should never happen.")
            return user

        # if we could not find the account, try to find the user by email
        user = await UserModel.get_one_or_none(where=(and_(UserModel.email == email)), tenant_uuid=tenant_uuid)
        return user

    async def get_or_create_user_from_id_token(self, id_token: dict[str, Any], tenant_uuid: str) -> UserModel:
        """
        Get or create a user from the userinfo dictionary returned by the OIDC provider.
        This is a placeholder implementation. In a real application, you would want to create a user in your database.
        """
        userinfo = id_token.get("userinfo")
        if not userinfo:
            raise OAuthError("Userinfo not found in token dictionary.")

        sub = userinfo.get("sub")
        if not sub:
            raise OAuthError("Required userinfo field 'sub' is missing.")

        user = await self.get_user_from_userinfo(userinfo=userinfo, tenant_uuid=tenant_uuid)
        if not user:
            # raises RegistrationDisabledException: a first-time OIDC login is a self-registration
            await RegistrationService.ensure_self_registration_enabled(tenant_uuid)
            user = await self.create_user_from_userinfo(userinfo=userinfo, tenant_uuid=tenant_uuid)
            await self.create_account_from_userinfo(user=user, id_token=id_token, tenant_uuid=tenant_uuid)

        return user
