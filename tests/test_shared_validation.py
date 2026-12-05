
"""Unit tests for shared authorization and validation rules (#184)."""

import pytest
from test_order_service import make_draft

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.repositories.order_repository import OrderRepository
from app.repositories.user_repository import (
    DuplicateEmailError,
    UserNotFoundError,
)
from app.schemas.user import User, UserRole
from app.services.auth_service import AccountDeactivatedError
from app.services.customer_service import CustomerNotAllowedError
from app.services.delivery_service import NotADriverError
from app.services.validation import (
    can_manage_restaurant,
    can_view_order,
    owns_order,
    owns_restaurant,
    require_active_account,
)


def make_user(
    role,
    user_id=4,
    restaurant_id=None,
    is_active=True,
):
    """Construct a user for validation without accessing user storage."""

    return User(
        id=user_id,
        email=f"user{user_id}@example.test",
        password_hash="unused-test-hash",
        name="Test User",
        role=role,
        restaurant_id=restaurant_id,
        is_active=is_active,
    )


@pytest.fixture
def order(tmp_path):
    """Create an isolated order belonging to customer 4 and restaurant 1."""

    repository = OrderRepository(tmp_path / "orders.json")

    return repository.add(
        make_draft(customer_id=4, restaurant_id=1)
    )


@pytest.mark.parametrize(
    "role, restaurant_id, expected",
    [
        (UserRole.restaurant_owner, 1, True),
        (UserRole.restaurant_owner, 2, False),
        (UserRole.customer, None, False),
        (UserRole.admin, None, False),
        (UserRole.driver, None, False),
    ],
)
def test_owns_restaurant(role, restaurant_id, expected):
    """Only the matching restaurant owner owns the restaurant."""

    user = make_user(role, restaurant_id=restaurant_id)

    assert owns_restaurant(user, 1) is expected


@pytest.mark.parametrize(
    "role, user_id, expected",
    [
        (UserRole.customer, 4, True),
        (UserRole.customer, 5, False),
        (UserRole.admin, 4, False),
        (UserRole.driver, 4, False),
    ],
)
def test_owns_order(order, role, user_id, expected):
    """Matching IDs are insufficient unless the user is a customer."""

    user = make_user(role, user_id=user_id)

    assert owns_order(user, order) is expected


@pytest.mark.parametrize(
    "role, restaurant_id, expected",
    [
        (UserRole.admin, None, True),
        (UserRole.restaurant_owner, 1, True),
        (UserRole.restaurant_owner, 2, False),
        (UserRole.customer, None, False),
        (UserRole.driver, None, False),
    ],
)
def test_can_manage_restaurant(role, restaurant_id, expected):
    """Only administrators and matching owners may manage restaurants."""

    user = make_user(role, restaurant_id=restaurant_id)

    assert can_manage_restaurant(user, 1) is expected


@pytest.mark.parametrize(
    "role, user_id, restaurant_id, expected",
    [
        (UserRole.admin, 1, None, True),
        (UserRole.customer, 4, None, True),
        (UserRole.customer, 5, None, False),
        (UserRole.restaurant_owner, 2, 1, True),
        (UserRole.restaurant_owner, 3, 2, False),
        (UserRole.driver, 7, None, False),
    ],
)
def test_can_view_order(
    order,
    role,
    user_id,
    restaurant_id,
    expected,
):
    """Order access depends on role and ownership."""

    user = make_user(
        role,
        user_id=user_id,
        restaurant_id=restaurant_id,
    )

    assert can_view_order(user, order) is expected


@pytest.mark.parametrize("role", list(UserRole))
def test_require_active_account_accepts_active_users(role):
    """Every active role passes the account-status check."""

    restaurant_id = (
        1 if role == UserRole.restaurant_owner else None
    )

    user = make_user(role, restaurant_id=restaurant_id)

    assert require_active_account(user) is user


@pytest.mark.parametrize(
    "error_type",
    [
        ForbiddenError,
        AccountDeactivatedError,
        CustomerNotAllowedError,
        NotADriverError,
    ],
)
def test_require_active_account_preserves_domain_error(error_type):
    """Deactivated accounts raise the error selected by the caller."""

    user = make_user(UserRole.customer, is_active=False)

    with pytest.raises(error_type, match="Account inactive"):
        require_active_account(
            user,
            error_type,
            "Account inactive",
        )


def test_user_repository_reuses_shared_domain_errors():
    """User repository exceptions follow the shared error hierarchy."""

    assert issubclass(UserNotFoundError, NotFoundError)
    assert issubclass(DuplicateEmailError, ConflictError)

    assert UserNotFoundError.code == "not_found"
    assert DuplicateEmailError.code == "conflict"
