from datetime import datetime
from typing import Annotated

from pydantic import EmailStr, Field, StringConstraints
from pydantic_extra_types.timezone_name import TimeZoneName

from brickworks.common.constants import LocaleEnum
from brickworks.core.schemas.base_schema import BaseSchema, PaginatedResponse


class UserBaseSchema(BaseSchema):
    uuid: str
    tenant_uuid: str
    given_name: str
    family_name: str
    email: str
    locale: LocaleEnum
    timezone_str: str
    timezone_str_updated_at: datetime | None = None


class UserWithRolesSchema(UserBaseSchema):
    effective_roles: list[str] = Field(default_factory=list)
    assigned_roles: list[str] = Field(default_factory=list)


class UserListResponse(PaginatedResponse[UserBaseSchema]):
    pass


class UpdateUserRequest(BaseSchema):
    given_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)] | None = None
    family_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)] | None = None
    locale: LocaleEnum | None = None
    timezone_str: TimeZoneName | None = None


class CreateUserRequest(BaseSchema):
    given_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    family_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    email: EmailStr
    locale: LocaleEnum | None = None


class AssignRoleRequest(BaseSchema):
    role_name: str
