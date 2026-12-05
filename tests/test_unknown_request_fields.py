"""Regression tests for unexpected request fields (#169).

Verify that client request bodies reject unknown fields with
HTTP 422 and do not modify any application data.

All tests operate on isolated temporary JSON files.
"""

import pytest


def snapshot_data(data_dir):
    """Capture all temporary JSON files for comparison."""

    return {
        path.name: path.read_bytes()
        for path in data_dir.glob("*.json")
    }


# Each request contains valid required fields plus one forbidden field.
@pytest.mark.parametrize(
    "method, path, role, body, extra_field",
    [
        (
            "POST",
            "/auth/login",
            None,
            {
                "email": "alice@foodapp.test",
                "password": "Password123!",
                "role": "admin",
            },
            "role",
        ),
        (
            "POST",
            "/cart/items",
            "customer",
            {
                "menu_item_id": 1,
                "quantity": 1,
                "price": 0.01,
            },
            "price",
        ),
        (
            "PATCH",
            "/cart/items/1",
            "customer",
            {"quantity": 2, "price": 0.01},
            "price",
        ),
        (
            "POST",
            "/restaurants",
            "admin",
            {
                "name": "Test Restaurant",
                "cuisine": "Italian",
                "id": 999,
            },
            "id",
        ),
        (
            "PATCH",
            "/restaurants/1",
            "owner1",
            {"name": "Updated Restaurant", "id": 999},
            "id",
        ),
        (
            "POST",
            "/restaurants/1/menu",
            "owner1",
            {
                "name": "Test Item",
                "category": "Mains",
                "price": 10.0,
                "restaurant_id": 2,
            },
            "restaurant_id",
        ),
        (
            "PATCH",
            "/restaurants/1/menu/items/1",
            "owner1",
            {"price": 10.0, "is_active": False},
            "is_active",
        ),
        (
            "POST",
            "/customers",
            None,
            {
                "name": "Test Customer",
                "email": "new@foodapp.test",
                "password": "Password123!",
                "role": "admin",
            },
            "role",
        ),
        (
            "PATCH",
            "/customers/me",
            "customer",
            {"name": "Updated Customer", "role": "admin"},
            "role",
        ),
    ],
)
def test_unknown_request_field_is_rejected(
    app_data, method, path, role, body, extra_field
):
    """Reject unexpected fields before any application data is saved."""

    client = app_data.client
    headers = app_data.headers[role] if role else {}

    # Ensure an existing cart item is available for the PATCH test.
    if method == "PATCH" and path == "/cart/items/1":
        response = client.post(
            "/cart/items",
            json={"menu_item_id": 1, "quantity": 1},
            headers=headers,
        )
        assert response.status_code == 200

    before = snapshot_data(app_data.data_dir)

    response = client.request(
        method,
        path,
        json=body,
        headers=headers,
    )

    assert response.status_code == 422

    # Verify that the unexpected field caused the validation error.
    assert any(
        error["type"] == "extra_forbidden"
        and error["loc"][-1] == extra_field
        for error in response.json()["detail"]
    )

    # Invalid requests must not create or modify stored records.
    assert snapshot_data(app_data.data_dir) == before


@pytest.mark.parametrize(
    "schema_name",
    [
        "LoginRequest",
        "CartItemAdd",
        "CartItemUpdate",
        "RestaurantCreate",
        "RestaurantUpdate",
        "MenuItemCreate",
        "MenuItemUpdate",
        "CustomerCreate",
        "CustomerUpdate",
        "OrderStatusUpdate",
        "DriverAssignment",
        "DeliveryStatusUpdate",
    ],
)
def test_openapi_forbids_extra_request_fields(client, schema_name):
    """Ensure the OpenAPI contract documents strict request bodies."""

    response = client.get("/openapi.json")
    assert response.status_code == 200

    schemas = response.json()["components"]["schemas"]

    assert schemas[schema_name]["additionalProperties"] is False
