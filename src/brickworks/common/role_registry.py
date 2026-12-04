import hashlib
import json
from dataclasses import dataclass, field


@dataclass
class Role:
    """
    Role definition. Roles are defined in code, not stored in the database.
    """

    name: str
    description: str
    inherits_roles: list["Role"] = field(default_factory=lambda: [])
    visible_in_ui: bool = False  # Whether this role can be assigned to users directly from the UI

    def add_inherited_role(self, role: "Role") -> None:
        """
        Add a role to this role's inheritance list.
        Raises ValueError if the role is already inherited or if it's a self-reference.

        This is useful when you want to extend an existing role from another brick:

        Example:
            # In your brick, extend the admin role
            from brickworks.common.roles import role_registry
            ROLE_COURSE_MANAGER = Role(name="course_manager", description="Can manage courses")
            role_registry.register_role(ROLE_COURSE_MANAGER)

            # Make admin inherit from course_manager
            admin_role = role_registry.get_role("admin")
            if admin_role:
                admin_role.add_inherited_role(ROLE_COURSE_MANAGER)
        """
        if role == self:
            raise ValueError(f"Role '{self.name}' cannot inherit from itself")

        if role in self.inherits_roles:
            raise ValueError(f"Role '{self.name}' already inherits from '{role.name}'")

        self.inherits_roles.append(role)

    def get_all_inherited_roles(self, visited: list[str] | None = None) -> list[str]:
        """
        Get all role names including inherited ones (recursive).
        """
        if visited is None:
            visited = []

        if self.name in visited:
            return visited

        visited.append(self.name)

        for inherited_role in self.inherits_roles:
            inherited_role.get_all_inherited_roles(visited)

        return visited


class RoleRegistry:
    """
    Registry for all roles in the system.
    """

    def __init__(self) -> None:
        self._roles: dict[str, Role] = {}

    def register_role(self, role: Role) -> None:
        if role.name in self._roles:
            raise ValueError(f"Role '{role.name}' is already registered.")
        self._roles[role.name] = role

    def get_role(self, role_name: str) -> Role | None:
        return self._roles.get(role_name)

    def get_role_or_raise(self, role_name: str) -> Role:
        """
        Get a role by name, raising ValueError if not found.
        Use this during role registration to ensure dependencies exist.
        """
        role = self._roles.get(role_name)
        if role is None:
            raise ValueError(f"Role '{role_name}' does not exist in the registry.")
        return role

    def get_all_roles(self) -> dict[str, Role]:
        return self._roles

    def _serialize_role_hierarchy(self) -> dict[str, list[str]]:
        """
        Serialize the role hierarchy to a deterministic dict structure.
        """
        hierarchy: dict[str, list[str]] = {}
        for role_name, role in sorted(self._roles.items()):
            hierarchy[role_name] = sorted([r.name for r in role.inherits_roles])
        return hierarchy

    def get_role_hierarchy_version(self) -> str:
        """
        Get a hash of the current role hierarchy structure.
        This changes whenever the role inheritance structure changes.
        """
        hierarchy = self._serialize_role_hierarchy()
        # Convert to JSON with sorted keys for deterministic output
        hierarchy_json = json.dumps(hierarchy, sort_keys=True)
        # Hash it
        return hashlib.sha256(hierarchy_json.encode()).hexdigest()


role_registry = RoleRegistry()
