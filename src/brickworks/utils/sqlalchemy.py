from typing import TYPE_CHECKING, Any, Literal, cast  # noqa: F401

from sqlalchemy.sql._typing import (
    _ColumnExpressionArgument,
    _ColumnExpressionOrStrLabelArgument,
)

if TYPE_CHECKING:
    from brickworks.core.models.base_dbmodel import BaseDBModel

TypeOrderBy = _ColumnExpressionOrStrLabelArgument[Any] | list[_ColumnExpressionOrStrLabelArgument[Any]]
TypeWhereClause = _ColumnExpressionArgument[bool]

AlwaysTrueWhereClause = cast(TypeWhereClause, 1 == 1)
AlwaysFalseWhereClause = cast(TypeWhereClause, 1 == 2)


def get_all_subclasses[T: "BaseDBModel"](cls: type[T]) -> set[type[T]]:
    """
    Get all subclasses of a given class, recursively.

    :param cls: The parent class.
    :return: A set of all subclasses.
    """
    subclasses = set(cls.__subclasses__())

    if hasattr(cls, "__tablename__"):
        # remove subclasses that have the same tablename as the parent
        # this is to avoid duplicates in the case of mixins
        subclasses = {subclass for subclass in subclasses if subclass.__tablename__ != cls.__tablename__}

    for subclass in cls.__subclasses__():
        subclasses.update(get_all_subclasses(subclass))

    return subclasses


def parse_order_by_to_dict(order_by: str) -> dict[str, Literal["asc", "desc"]]:
    """
    Parse an order_by query parameter string into a dictionary.

    This function parses a comma-separated order_by string and returns a dictionary
    mapping column names to their sort direction.

    Args:
        order_by: A comma-separated string of column names with optional direction.
                  Format: "column1:asc,column2:desc" or "column1,column2:desc"
                  If no direction is specified, defaults to ascending.

    Returns:
        A dictionary mapping column names to sort directions ("asc" or "desc")

    Example:
        >>> parse_order_by_to_dict("name:asc,created_at:desc")
        {'name': 'asc', 'created_at': 'desc'}
    """
    result: dict[str, Literal["asc", "desc"]] = {}

    for order_clause in order_by.split(","):
        order_clause = order_clause.strip()
        if not order_clause:
            continue

        # Parse column name and direction
        if ":" in order_clause:
            column_name, direction_str = order_clause.split(":", 1)
            column_name = column_name.strip()
            direction_str = direction_str.strip().lower()
            if direction_str not in ("asc", "desc"):
                continue  # Skip invalid directions
            direction: Literal["asc", "desc"] = direction_str
        else:
            column_name = order_clause
            direction = "asc"

        result[column_name] = direction

    return result


def parse_order_by_string[T: "BaseDBModel"](
    order_by: str, model: type[T], allowed_columns: set[str] | None = None
) -> list[_ColumnExpressionOrStrLabelArgument[Any]]:
    """
    Parse an order_by query parameter string into SQLAlchemy order_by clauses.

    This function safely parses and validates user input to prevent SQL injection
    and unauthorized column access. Only columns that exist on the model (or are
    explicitly allowed) can be used for ordering.

    Args:
        order_by: A comma-separated string of column names with optional direction.
                  Format: "column1:asc,column2:desc" or "column1,column2:desc"
                  If no direction is specified, defaults to ascending.
        model: The SQLAlchemy model class whose columns should be used.
        allowed_columns: Optional set of column names that are allowed to be used.
                        If None, all columns on the model are allowed.

    Returns:
        A list of SQLAlchemy order_by clauses that can be passed to query.order_by()

    Example:
        >>> clauses = parse_order_by_string("name:asc,created_at:desc", TenantModel)
        >>> query.order_by(*clauses)

    Raises:
        ValueError: If a column name is not allowed or doesn't exist on the model.
    """
    order_by_dict = parse_order_by_to_dict(order_by)
    order_by_clauses: list[_ColumnExpressionOrStrLabelArgument[Any]] = []

    existing_column_names = [column.name for column in model.__table__.columns]

    for column_name, direction in order_by_dict.items():
        # Validate column name exists on model
        if column_name not in existing_column_names:
            raise ValueError(f"Column '{column_name}' does not exist on {model.__name__}")

        # If allowed_columns is specified, check if column is in the list
        if allowed_columns is not None and column_name not in allowed_columns:
            raise ValueError(f"Column '{column_name}' is not allowed for ordering")

        # Get the column and apply direction
        column = getattr(model, column_name)
        if direction == "asc":
            order_by_clauses.append(column.asc())
        else:
            order_by_clauses.append(column.desc())

    return order_by_clauses
