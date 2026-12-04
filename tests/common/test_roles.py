from brickworks.common.role_registry import Role, RoleRegistry

test_role_registry = RoleRegistry()

ROLE_A = Role(name="role_a", description="Role A")
ROLE_B = Role(name="role_b", description="Role B", inherits_roles=[ROLE_A])
ROLE_C = Role(name="role_c", description="Role C", inherits_roles=[ROLE_B])

test_role_registry.register_role(ROLE_A)
test_role_registry.register_role(ROLE_B)
test_role_registry.register_role(ROLE_C)


class TestRoleRegistry:
    def test_register_and_get_role(self) -> None:
        role = Role(name="test_role", description="A test role")
        test_role_registry.register_role(role)
        retrieved_role = test_role_registry.get_role("test_role")
        assert retrieved_role == role

    def test_get_all_roles(self) -> None:
        all_roles = test_role_registry.get_all_roles()
        assert "role_a" in all_roles
        assert "role_b" in all_roles
        assert "role_c" in all_roles

    def test_inherited_roles(self) -> None:
        role_c = test_role_registry.get_role_or_raise("role_c")
        inherited_roles = role_c.get_all_inherited_roles()
        assert set(inherited_roles) == {"role_a", "role_b", "role_c"}

    def test_register_duplicate_role_raises(self) -> None:
        role = Role(name="role_a", description="Duplicate Role A")
        try:
            test_role_registry.register_role(role)
            raise AssertionError("Expected ValueError for duplicate role registration")
        except ValueError as e:
            assert str(e) == "Role 'role_a' is already registered."

    def test_loop_in_inheritance(self) -> None:
        role_x = Role(name="role_x", description="Role X")
        role_y = Role(name="role_y", description="Role Y", inherits_roles=[role_x])
        role_x.inherits_roles.append(role_y)  # Create a loop

        test_registry = RoleRegistry()
        test_registry.register_role(role_x)
        test_registry.register_role(role_y)

        inherited_roles = role_y.get_all_inherited_roles()
        assert set(inherited_roles) == {"role_x", "role_y"}

    def test_get_role_returns_none_for_missing_role(self) -> None:
        role = test_role_registry.get_role("non_existent_role")
        assert role is None

    def test_get_role_or_raise_returns_role(self) -> None:
        role = test_role_registry.get_role_or_raise("role_a")
        assert role is not None
        assert role.name == "role_a"

    def test_get_role_or_raise_raises_for_missing_role(self) -> None:
        try:
            test_role_registry.get_role_or_raise("non_existent_role")
            raise AssertionError("Expected ValueError for missing role")
        except ValueError as e:
            assert str(e) == "Role 'non_existent_role' does not exist in the registry."

    def test_role_hierarchy_version_is_deterministic(self) -> None:
        # Getting the version multiple times should return the same hash
        version1 = test_role_registry.get_role_hierarchy_version()
        version2 = test_role_registry.get_role_hierarchy_version()
        assert version1 == version2
        assert len(version1) == 64  # SHA256 hash length

    def test_role_hierarchy_version_changes_with_structure(self) -> None:
        test_registry1 = RoleRegistry()
        test_registry1.register_role(Role(name="role_1", description="Role 1"))
        version1 = test_registry1.get_role_hierarchy_version()

        test_registry2 = RoleRegistry()
        test_registry2.register_role(Role(name="role_1", description="Role 1"))
        test_registry2.register_role(
            Role(
                name="role_2",
                description="Role 2",
                inherits_roles=[test_registry2.get_role_or_raise("role_1")],
            )
        )
        version2 = test_registry2.get_role_hierarchy_version()

        # Different hierarchy should produce different version
        assert version1 != version2

    def test_add_inherited_role(self) -> None:
        role_parent = Role(name="parent", description="Parent Role")
        role_child = Role(name="child", description="Child Role")

        # Add inheritance
        role_child.add_inherited_role(role_parent)

        assert role_parent in role_child.inherits_roles
        assert set(role_child.get_all_inherited_roles()) == {"parent", "child"}

    def test_add_inherited_role_duplicate_raises(self) -> None:
        role_parent = Role(name="parent", description="Parent Role")
        role_child = Role(name="child", description="Child Role")

        role_child.add_inherited_role(role_parent)

        # Try to add the same role again
        try:
            role_child.add_inherited_role(role_parent)
            raise AssertionError("Expected ValueError for duplicate inheritance")
        except ValueError as e:
            assert str(e) == "Role 'child' already inherits from 'parent'"

    def test_add_inherited_role_self_reference_raises(self) -> None:
        role = Role(name="self_ref", description="Self Reference Role")

        try:
            role.add_inherited_role(role)
            raise AssertionError("Expected ValueError for self-reference")
        except ValueError as e:
            assert str(e) == "Role 'self_ref' cannot inherit from itself"

    def test_add_inherited_role_extends_existing_hierarchy(self) -> None:
        # Create a hierarchy: child -> parent
        role_parent = Role(name="parent", description="Parent Role")
        role_child = Role(name="child", description="Child Role", inherits_roles=[role_parent])

        # Add another role to the child
        role_grandparent = Role(name="grandparent", description="Grandparent Role")
        role_child.add_inherited_role(role_grandparent)

        assert set(role_child.get_all_inherited_roles()) == {"parent", "child", "grandparent"}

    def test_extend_role_from_another_brick(self) -> None:
        """Test the pattern of extending a role from another brick/module."""
        # Simulate brickworks.auth defining admin role
        auth_registry = RoleRegistry()
        role_viewer = Role(name="viewer", description="Can view")
        role_admin = Role(name="admin", description="Admin", inherits_roles=[role_viewer])
        auth_registry.register_role(role_viewer)
        auth_registry.register_role(role_admin)

        # Simulate app.courses defining course_manager and extending admin
        role_course_manager = Role(name="course_manager", description="Can manage courses")
        auth_registry.register_role(role_course_manager)

        # Extend admin to inherit from course_manager
        admin = auth_registry.get_role("admin")
        assert admin is not None
        admin.add_inherited_role(role_course_manager)

        # Admin should now have viewer and course_manager permissions
        assert set(admin.get_all_inherited_roles()) == {"viewer", "admin", "course_manager"}
