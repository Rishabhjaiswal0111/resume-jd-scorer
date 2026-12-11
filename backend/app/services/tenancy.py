"""Who belongs together (docs/adr/0018). Every team-wide or candidate-facing read filters
through these, so "same institute" is written once.

- A staff account sees its institute: jobs owned by its institute's staff, its students,
  its programmes. A platform admin outside any institute sees the platform's own (staff
  with no institute), never an institute's data through team pages; the admin console
  has its own endpoints.
- A student sees jobs published by their institute's staff, or, on their own, by the
  platform's staff.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, select

from app.db.models import STAFF_ROLES, User


def same_org(column: Any, organization_id: UUID | None) -> ColumnElement[bool]:
    """column = organization_id, where NULL matches NULL (the platform's own)."""
    result: ColumnElement[bool] = column.is_not_distinct_from(organization_id)
    return result


def staff_ids(organization_id: UUID | None) -> Any:
    """Subquery: the staff accounts of this institute (or the platform's, for None)."""
    return select(User.id).where(
        same_org(User.organization_id, organization_id), User.role.in_(STAFF_ROLES)
    )


def is_staff_of(user: User, organization_id: UUID | None) -> bool:
    return user.role in STAFF_ROLES and user.organization_id == organization_id
