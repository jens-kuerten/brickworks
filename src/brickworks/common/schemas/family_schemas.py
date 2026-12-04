from brickworks.core.schemas.base_schema import BaseSchema


class FamilyMemberSchema(BaseSchema):
    uuid: str
    given_name: str
    family_name: str
    email: str
    is_dependent: bool
