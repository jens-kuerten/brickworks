from urllib.parse import urlparse

from sqlalchemy import String, or_
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.exceptions import InvalidDomainException
from brickworks.core.exceptions import DuplicateException
from brickworks.core.models.base_dbmodel import BaseDBModel


class TenantModel(BaseDBModel):
    """
    Tenant model representing a tenant in the system.
    """

    __tablename__ = "bw_tenants"

    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)  # e.g. "tenant1"
    domain: Mapped[str] = mapped_column(String, unique=True, nullable=False)  # e.g. "tenant1.example.com"
    description: Mapped[str] = mapped_column(
        String, nullable=False, server_default=""
    )  # e.g. "Tenant 1 for example.com"
    active: Mapped[bool] = mapped_column(nullable=False, server_default="true", default=True)

    @classmethod
    async def get_by_domain(cls, url: str) -> "TenantModel | None":
        # extract the domain from the url
        parsed_url = urlparse(url)
        domain = parsed_url.netloc
        return await cls.get_one_or_none(where=(cls.domain == domain))

    @classmethod
    async def create(cls, name: str, domain: str, description: str = "", active: bool = True) -> "TenantModel":
        validated_domain = cls.validate_domain(domain)
        if not validated_domain:
            raise InvalidDomainException(f"Invalid domain format: {domain}")
        if not await cls.is_unique(domain=domain, name=name):
            raise DuplicateException("Tenant with the same name or domain already exists.")
        tenant = cls(name=name, domain=validated_domain, description=description, active=active)
        await tenant.persist()
        return tenant

    @classmethod
    async def is_unique(cls, domain: str, name: str, self_uuid: str | None = None) -> bool:
        existing_tenants = await cls.get_list(where=(or_(cls.domain == domain, cls.name == name)))
        if self_uuid:
            existing_tenants = [tenant for tenant in existing_tenants if tenant.uuid != self_uuid]
        return len(existing_tenants) == 0

    @staticmethod
    def validate_domain(domain: str) -> str | None:
        # validates and returns the domain if valid, else None
        parsed_url = urlparse(f"http://{domain}")
        return parsed_url.netloc if all([parsed_url.scheme, parsed_url.netloc]) else None
