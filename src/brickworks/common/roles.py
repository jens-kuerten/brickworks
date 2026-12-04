from brickworks.common.role_registry import Role, role_registry

# Define all roles in your system
# ------------ PERMISSION ROLES ------------

ROLE_USER_VIEW = Role(name="user_view", description="Can view users")

ROLE_USER_UPDATE = Role(
    name="user_update",
    description="Can edit users",
    inherits_roles=[ROLE_USER_VIEW],
)

ROLE_CONFIGURATION_UPDATE = Role(name="configuration_update", description="Can manage configurations")


# ------------ ASSIGNABLE (COMPOSITE) ROLES ------------
ROLE_USER_MANAGER = Role(
    name="user_manager",
    description="Can create and delete users",
    inherits_roles=[ROLE_USER_UPDATE],
    visible_in_ui=True,
)

ROLE_ADMIN = Role(
    name="admin",
    description="Can manage the tenant",
    inherits_roles=[ROLE_USER_MANAGER, ROLE_CONFIGURATION_UPDATE],
    visible_in_ui=True,
)

ROLE_SUPERADMIN = Role(
    name="superadmin",
    description="Full system access",
    inherits_roles=[ROLE_ADMIN],
    visible_in_ui=True,
)

ROLE_DEPENDENT = Role(
    name="dependent",
    description="A managed child/dependent account - cannot switch profiles or manage a family",
    visible_in_ui=False,
)

ROLE_GUARDIAN = Role(
    name="guardian",
    description="Owns or co-manages a family - assigned automatically when starting a family or "
    "accepting an invitation as a parent",
    visible_in_ui=False,
)

# Register roles
role_registry.register_role(ROLE_USER_VIEW)
role_registry.register_role(ROLE_USER_UPDATE)
role_registry.register_role(ROLE_USER_MANAGER)
role_registry.register_role(ROLE_SUPERADMIN)
role_registry.register_role(ROLE_CONFIGURATION_UPDATE)
role_registry.register_role(ROLE_ADMIN)
role_registry.register_role(ROLE_DEPENDENT)
role_registry.register_role(ROLE_GUARDIAN)
