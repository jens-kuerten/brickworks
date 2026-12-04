from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

from brickworks.core.schemas.base_schema import BaseSchema, PaginatedResponse


def domain_without_protocol(domain: str) -> str:
    if domain.startswith("http://") or domain.startswith("https://"):
        raise ValueError(f"Domain '{domain}' should not include protocol (http:// or https://)")
    return domain


class TenantBaseSchema(BaseSchema):
    uuid: str
    name: str
    domain: str
    description: str
    active: bool
    created_at: datetime
    updated_at: datetime


class TenantListResponse(PaginatedResponse[TenantBaseSchema]):
    pass


class CreateTenantRequest(BaseSchema):
    name: Annotated[
        str,
        StringConstraints(min_length=1, max_length=100, strip_whitespace=True),
    ]
    domain: Annotated[
        str,
        AfterValidator(domain_without_protocol),
        StringConstraints(min_length=1, max_length=100, strip_whitespace=True),
    ]
    description: Annotated[str, StringConstraints(max_length=255)] = ""
    active: bool = True


class UpdateTenantRequest(BaseSchema):
    name: Annotated[str | None, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)] = None
    domain: Annotated[
        str | None,
        AfterValidator(domain_without_protocol),
        StringConstraints(min_length=1, max_length=100, strip_whitespace=True),
    ] = None
    description: Annotated[str | None, StringConstraints(max_length=255)] = None
    active: bool | None = None
