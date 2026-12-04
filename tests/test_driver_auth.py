"""Tests for driver authentication and role enforcement (#151).

Verifies that demo drivers can sign in but cannot access
endpoints reserved for customers, restaurant owners, or admins.
All tests operate on isolated temporary data.
"""
import pytest

from app.api.dependencies import require_role
from app.schemas.user import UserRole


# Verify that both seeded driver accounts can authenticate.
@pytest.mark.parametrize("number", [1, 2])
def test_driver_can_login(client, number):
    response = client.post(
        "/auth/login",
        json={
            "email": f"driver{number}@foodapp.test",
            "password": "Password123!",
        },
    )

    assert response.status_code == 200
    assert response.json()["role"] == "driver"
    assert response.json()["token"]


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/cart", None),
        ("GET", "/customers/me", None),
        ("GET", "/customers/me/orders", None),
        ("GET", "/customers/4", None),
        ("GET", "/customers/4/orders", None),
        ("PATCH", "/restaurants/1", {"name": "Updated"}),
        ("POST", "/restaurants", {
            "name": "Test Restaurant",
            "cuisine": "Italian",
        }),
    ],
)
# Drivers must not have access to endpoints reserved for other roles.
def test_driver_cannot_access_other_roles(
    client, driver_headers, method, path, body
):
    response = client.request(
        method, path, headers=driver_headers, json=body
    )

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"

# Ensure the existing role dependency supports the new driver role.
def test_require_role_accepts_driver():
    assert callable(require_role("driver"))
    assert callable(require_role(UserRole.driver))
