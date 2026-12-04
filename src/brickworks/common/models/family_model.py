from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel


class FamilyModel(WithTenantBaseDBModel, kw_only=True):
    """
    A family groups one or more guardians with one or more dependents.
    Membership itself lives on UserModel.family_uuid, not here - a family
    row only needs to exist so that FK has somewhere to point. There is
    exactly one family per guardian group and it's never shown on its own,
    so it carries no other data.
    """

    __tablename__ = "bw_families"
