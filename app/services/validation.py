
"""Shared authorization and account validation rules (#184).

These helpers do not access storage or modify application data.
Services remain responsible for loading records and selecting
the appropriate error for each operation.
"""

from app.core.errors import DomainError, ForbiddenError
from app.schemas.order import Order
from app.schemas.user import User, UserRole


def owns_restaurant(user: User, restaurant_id: int) -> bool:
    """Return whether the user owns the specified restaurant."""

    return (
        user.role == UserRole.restaurant_owner
        and user.restaurant_id == restaurant_id
    )


def owns_order(user: User, order: Order) -> bool:
    """Return whether the order belongs to this customer."""

    return (
        user.role == UserRole.customer
        and user.id == order.customer_id
    )


def can_manage_restaurant(
    user: User, restaurant_id: int
) -> bool:
    """Administrators and the restaurant's owner may manage it."""

    return (
        user.role == UserRole.admin
        or owns_restaurant(user, restaurant_id)
    )


def can_view_order(user: User, order: Order) -> bool:
    """Check customer, restaurant owner and admin order access.

    Driver access to deliveries is checked separately because
    drivers are not permitted to use the general order endpoint.
    """

    return (
        owns_order(user, order)
        or can_manage_restaurant(user, order.restaurant_id)
    )


def require_active_account(
    user: User,
    error_type: type[DomainError] = ForbiddenError,
    message: str = "This account has been deactivated",
) -> User:
    """Reject deactivated accounts using the caller's domain error.

    The caller must supply the current stored user, rather than
    relying on an outdated account object.
    """

    if not user.is_active:
        raise error_type(message)

    return user
