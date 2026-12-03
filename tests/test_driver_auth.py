
import pytest

from app.api.dependencies import require_role
from app.schemas.user import UserRole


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


@pytest.fixture
def driver_headers(client):
    response = client.post(
        "/auth/login",
        json={
            "email": "driver1@foodapp.test",
            "password": "Password123!",
        },
    )

    assert response.status_code == 200
    return {
        "Authorization": f"Bearer {response.json()['token']}"
    }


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
def test_driver_cannot_access_other_roles(
    client, driver_headers, method, path, body
):
    response = client.request(
        method, path, headers=driver_headers, json=body
    )

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_require_role_accepts_driver():
    assert callable(require_role("driver"))
    assert callable(require_role(UserRole.driver))
