from enum import StrEnum

from brickworks.core.schemas.base_schema import BaseSchema


class ConfigurationType(StrEnum):
    TIPTAP = "tiptap"
    BOOLEAN = "boolean"
    STRING = "string"
    INTEGER = "integer"
    FILE = "file"
    IMAGE = "image"
    CUSTOM = "custom"


class ConfigurationBaseSchema(BaseSchema):
    key: str
    type: ConfigurationType
    description: str
    default: str
    read_role: str | None = None
    write_role: str | None = None


class ConfigurationSchema(ConfigurationBaseSchema):
    uuid: str
    value: str
    file_url: str | None = None


class ConfigurationSchemaListResponse(BaseSchema):
    configurations: dict[str, ConfigurationSchema]


class ConfigurationUpdateRequest(BaseSchema):
    value: str


class ConfigurationBatchUpdateRequest(BaseSchema):
    configurations: dict[str, str]
