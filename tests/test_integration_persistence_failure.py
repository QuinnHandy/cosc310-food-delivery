
"""Integration tests for persistence failures (#179).

Checkout failure coverage already exists in
test_checkout_save_failures.py (#164).

These tests extend failure coverage to delivery pickup and
completion through the real HTTP API, using failing repositories
and isolated temporary data.
"""

import pytest

from app.api.dependencies import (
    get_delivery_repository,
    get_order_repository,
)
from app.core.errors import DataAccessError
from app.main import app
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderRepository


class FailingOrderRepository(OrderRepository):
    """Allow normal reads but simulate a failed order status save."""

    def update_status(self, order_id, new_status, changed_by):
        raise DataAccessError("Simulated order save failure")


class FailingDeliveryRepository(DeliveryRepository):
    """Allow normal reads but simulate a failed delivery update."""

    def update(self, delivery):
        raise DataAccessError("Simulated delivery save failure")


def ok(response, status=200):
    """Verify the expected HTTP status and return the response body."""

    assert response.status_code == status, response.text
    return response.json()


def create_assigned_delivery(app_data):
    """Create a real order and assign a driver through the API."""

    client, h = app_data.client, app_data.headers

    # Customer adds an item and completes checkout.
    ok(
        client.post(
            "/cart/items",
            json={"menu_item_id": 1, "quantity": 2},
            headers=h["customer"],
        )
    )

    order = ok(
        client.post("/checkout", headers=h["customer"]),
        201,
    )

    order_id = order["id"]

    # Restaurant owner prepares the order for pickup.
    for status in ("accepted", "preparing", "ready_for_pickup"):
        updated = ok(
            client.patch(
                f"/orders/{order_id}/status",
                json={"status": status},
                headers=h["owner1"],
            )
        )

        assert updated["status"] == status

    # Create a delivery for the ready order.
    delivery = ok(
        client.post(
            f"/orders/{order_id}/delivery",
            headers=h["owner1"],
        ),
        201,
    )

    delivery_id = delivery["id"]

    # Assign the delivery to driver 1.
    assigned = ok(
        client.patch(
            f"/deliveries/{delivery_id}/driver",
            json={"driver_id": 7},
            headers=h["owner1"],
        )
    )

    assert assigned["status"] == "assigned"
    assert assigned["driver_id"] == 7

    return order_id, delivery_id


@pytest.mark.parametrize(
    "target_status, previous_delivery, previous_order, expected_order",
    [
        (
            "picked_up",
            "assigned",
            "ready_for_pickup",
            "out_for_delivery",
        ),
        (
            "delivered",
            "picked_up",
            "out_for_delivery",
            "delivered",
        ),
    ],
)
@pytest.mark.parametrize("failing_repository", ["order", "delivery"])
def test_delivery_save_failure_preserves_consistency(
    app_data,
    monkeypatch,
    target_status,
    previous_delivery,
    previous_order,
    expected_order,
    failing_repository,
):
    """Failed delivery operations must not leave partial workflow state."""

    client, h = app_data.client, app_data.headers

    order_id, delivery_id = create_assigned_delivery(app_data)

    # For completion tests, first perform a successful pickup.
    if target_status == "delivered":
        picked_up = ok(
            client.patch(
                f"/deliveries/{delivery_id}/status",
                json={"status": "picked_up"},
                headers=h["driver1"],
            )
        )

        assert picked_up["status"] == "picked_up"

    # Capture the existing order and delivery before injecting failure.
    order_before = ok(
        client.get(
            f"/orders/{order_id}",
            headers=h["customer"],
        )
    )

    delivery_before = ok(
        client.get(
            f"/deliveries/{delivery_id}",
            headers=h["driver1"],
        )
    )

    assert order_before["status"] == previous_order
    assert delivery_before["status"] == previous_delivery

    order_file = app_data.data_dir / "orders.json"
    delivery_file = app_data.data_dir / "deliveries.json"

    stored_order_before = order_file.read_bytes()
    stored_delivery_before = delivery_file.read_bytes()

    # Inject a failing repository only for the attempted transition.
    # The context restores the original dependency automatically.
    with monkeypatch.context() as patch:
        if failing_repository == "order":
            repository = FailingOrderRepository(order_file)
            provider = get_order_repository
        else:
            repository = FailingDeliveryRepository(delivery_file)
            provider = get_delivery_repository

        patch.setitem(
            app.dependency_overrides,
            provider,
            lambda: repository,
        )

        response = client.patch(
            f"/deliveries/{delivery_id}/status",
            json={"status": target_status},
            headers=h["driver1"],
        )

    # Storage failures must return a clean application error.
    assert response.status_code == 500
    assert response.json() == {
        "detail": "Could not access application data",
        "code": "data_access_error",
    }

    # Read the actual persisted records using normal repositories.
    order_after = ok(
        client.get(
            f"/orders/{order_id}",
            headers=h["customer"],
        )
    )

    delivery_after = ok(
        client.get(
            f"/deliveries/{delivery_id}",
            headers=h["driver1"],
        )
    )

    # Neither workflow status may advance after a failed save.
    assert order_after["status"] == previous_order
    assert delivery_after["status"] == previous_delivery

    # The order snapshot and status history must remain unchanged.
    assert order_after == order_before
    assert order_file.read_bytes() == stored_order_before

    # A compensating delivery write may refresh updated_at.
    # All other delivery fields must remain unchanged.
    assert {
        key: value
        for key, value in delivery_after.items()
        if key != "updated_at"
    } == {
        key: value
        for key, value in delivery_before.items()
        if key != "updated_at"
    }

    # If the initial delivery save failed, no delivery write occurred.
    if failing_repository == "delivery":
        assert delivery_file.read_bytes() == stored_delivery_before

    # Failed transitions must not generate restaurant revenue.
    assert ok(
        client.get(
            "/reports/revenue-by-restaurant",
            headers=h["admin"],
        )
    ) == []

    # Once storage is restored, the same transition must succeed.
    retried = ok(
        client.patch(
            f"/deliveries/{delivery_id}/status",
            json={"status": target_status},
            headers=h["driver1"],
        )
    )

    assert retried["status"] == target_status

    final_order = ok(
        client.get(
            f"/orders/{order_id}",
            headers=h["customer"],
        )
    )

    assert final_order["status"] == expected_order

    # Only the successful retry may add a status history entry.
    assert len(final_order["status_history"]) == (
        len(order_before["status_history"]) + 1
    )

    assert final_order["status_history"][:-1] == (
        order_before["status_history"]
    )

    # Revenue is recorded only if delivery completed successfully.
    revenue = ok(
        client.get(
            "/reports/revenue-by-restaurant",
            headers=h["admin"],
        )
    )

    if target_status == "delivered":
        assert len(revenue) == 1
        assert revenue[0]["order_count"] == 1
        assert revenue[0]["revenue"] == final_order["subtotal"]
    else:
        assert revenue == []
