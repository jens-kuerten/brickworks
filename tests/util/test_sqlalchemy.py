import pytest
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.core.models.base_dbmodel import BaseDBModel
from brickworks.utils.sqlalchemy import parse_order_by_string, parse_order_by_to_dict


# Create a test model that extends BaseDBModel for testing purposes
class TestModel(BaseDBModel):
    __tablename__ = "test_model"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


def test_parse_order_by_to_dict_simple() -> None:
    """Test parsing simple order_by strings."""
    result = parse_order_by_to_dict("name")
    assert result == {"name": "asc"}


def test_parse_order_by_to_dict_with_direction() -> None:
    """Test parsing order_by with explicit directions."""
    result = parse_order_by_to_dict("name:asc,created_at:desc")
    assert result == {"name": "asc", "created_at": "desc"}


def test_parse_order_by_to_dict_mixed() -> None:
    """Test parsing mixed implicit and explicit directions."""
    result = parse_order_by_to_dict("name,created_at:desc,updated_at:asc")
    assert result == {"name": "asc", "created_at": "desc", "updated_at": "asc"}


def test_parse_order_by_to_dict_whitespace() -> None:
    """Test that whitespace is handled correctly."""
    result = parse_order_by_to_dict(" name : asc , created_at : desc ")
    assert result == {"name": "asc", "created_at": "desc"}


def test_parse_order_by_to_dict_empty_string() -> None:
    """Test parsing empty string."""
    result = parse_order_by_to_dict("")
    assert result == {}


def test_parse_order_by_to_dict_empty_clauses() -> None:
    """Test that empty clauses are skipped."""
    result = parse_order_by_to_dict("name,,created_at")
    assert result == {"name": "asc", "created_at": "asc"}


def test_parse_order_by_to_dict_invalid_direction() -> None:
    """Test that invalid directions are skipped."""
    result = parse_order_by_to_dict("name:invalid,created_at:desc")
    assert result == {"created_at": "desc"}


def test_parse_order_by_to_dict_case_insensitive() -> None:
    """Test that direction is case-insensitive."""
    result = parse_order_by_to_dict("name:ASC,created_at:DESC,updated_at:AsC")
    assert result == {"name": "asc", "created_at": "desc", "updated_at": "asc"}


def test_parse_order_by_string_simple() -> None:
    """Test parsing simple order_by string with SQLAlchemy model."""
    clauses = parse_order_by_string("name", TestModel)
    assert len(clauses) == 1  # type: ignore[index]
    assert str(clauses[0]).endswith("name ASC")  # type: ignore[index]


def test_parse_order_by_string_multiple() -> None:
    """Test parsing multiple columns."""
    clauses = parse_order_by_string("name:asc,created_at:desc", TestModel)
    assert len(clauses) == 2  # type: ignore[index]
    assert str(clauses[0]).endswith("name ASC")  # type: ignore[index]
    assert str(clauses[1]).endswith("created_at DESC")  # type: ignore[index]


def test_parse_order_by_string_invalid_column() -> None:
    """Test that invalid column names raise ValueError."""
    with pytest.raises(ValueError, match="Column 'nonexistent' does not exist"):
        parse_order_by_string("nonexistent", TestModel)


def test_parse_order_by_string_allowed_columns() -> None:
    """Test that allowed_columns parameter filters correctly."""
    # Should work with allowed column
    clauses = parse_order_by_string("name", TestModel, allowed_columns={"name", "description"})
    assert len(clauses) == 1  # type: ignore[index]

    # Should fail with non-allowed column
    with pytest.raises(ValueError, match="Column 'created_at' is not allowed"):
        parse_order_by_string("created_at", TestModel, allowed_columns={"name", "description"})


def test_parse_order_by_string_empty() -> None:
    """Test parsing empty order_by string."""
    clauses = parse_order_by_string("", TestModel)
    assert len(clauses) == 0  # type: ignore[index]


def test_parse_order_by_string_mixed_valid_invalid() -> None:
    """Test that valid columns are processed even if some are invalid."""
    # Invalid columns should raise error before valid ones are processed
    with pytest.raises(ValueError):
        parse_order_by_string("name,invalid_column,created_at", TestModel)


def test_parse_order_by_string_preserves_order() -> None:
    """Test that the order of columns is preserved."""
    clauses = parse_order_by_string("created_at,name,updated_at", TestModel)
    assert len(clauses) == 3  # type: ignore[index]
    # Check order is preserved by examining the column names in order
    assert "created_at" in str(clauses[0])  # type: ignore[index]
    assert "name" in str(clauses[1])  # type: ignore[index]
    assert "updated_at" in str(clauses[2])  # type: ignore[index]


def test_parse_order_by_string_desc_direction() -> None:
    """Test descending order is applied correctly."""
    clauses = parse_order_by_string("name:desc", TestModel)
    assert len(clauses) == 1  # type: ignore[index]
    assert str(clauses[0]).endswith("name DESC")  # type: ignore[index]
