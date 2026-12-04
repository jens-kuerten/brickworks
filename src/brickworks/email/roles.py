from brickworks.common.role_registry import Role, role_registry
from brickworks.common.roles import ROLE_ADMIN

ROLE_EMAIL_MANAGER = Role(
    name="email_manager",
    description="Can manage the tenant's own email sending connectors (Mailjet, SMTP)",
)

ROLE_ADMIN.add_inherited_role(ROLE_EMAIL_MANAGER)

role_registry.register_role(ROLE_EMAIL_MANAGER)
