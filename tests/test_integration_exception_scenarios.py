
"""End-to-end exception scenario tests for Milestone 3 (#177).

Complements the existing checkout revalidation tests by
covering delivery address changes and cancelled orders.

All API calls use isolated temporary data.
"""

import pytest


def place_order(client, headers):
    """Add an item to the cart and complete checkout through the API."""

    response = client.post(
        "/cart/items",
        json={"menu_item_id": 1, "quantity": 2},
        headers=headers,
    )
    assert response.status_code == 200

    response = client.post(
        "/checkout",
        headers=headers,
    )
    assert response.status_code == 201

    return response.json()


def test_new_order_uses_updated_delivery_address(
    client, customer_headers
):
    """New orders use the current address without changing old orders."""

    # Place the first order using the original customer address.
    first_order = place_order(client, customer_headers)
    original_address = first_order["delivery_address"]

    new_address = "456 Integration Lane, Kelowna, BC"
    assert original_address != new_address

    # Update the customer's delivery address through the API.
    response = client.patch(
        "/customers/me",
        json={"delivery_address": new_address},
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert response.json()["delivery_address"] == new_address

    # A subsequent checkout must use the updated address.
    second_order = place_order(client, customer_headers)

    assert second_order["id"] != first_order["id"]
    assert second_order["delivery_address"] == new_address

    # The first order must retain its complete original snapshot.
    response = client.get(
        f"/orders/{first_order['id']}",
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert response.json() == first_order

    # Verify both addresses are also correct in order history.
    response = client.get(
        "/customers/me/orders",
        headers=customer_headers,
    )

    assert response.status_code == 200

    orders = {
        order["id"]: order
        for order in response.json()
    }

    assert orders[first_order["id"]]["delivery_address"] == original_address
    assert orders[second_order["id"]]["delivery_address"] == new_address


@pytest.mark.parametrize("initial_status", ["placed", "accepted"])
def test_cancelled_order_rejects_further_transitions(
    client,
    customer_headers,
    owner_headers,
    initial_status,
):
    """An eligible order can be cancelled but cannot progress afterwards."""

    # Create a real order through checkout instead of seeding storage.
    order = place_order(client, customer_headers)
    order_id = order["id"]

    assert order["status"] == "placed"

    # Exercise cancellation from both eligible order statuses.
    if initial_status == "accepted":
        response = client.patch(
            f"/orders/{order_id}/status",
            json={"status": "accepted"},
            headers=owner_headers,
        )

        assert response.status_code == 200
        assert response.json()["status"] == "accepted"

    # The customer cancels their own eligible order.
    response = client.post(
        f"/orders/{order_id}/cancel",
        headers=customer_headers,
    )

    assert response.status_code == 200

    cancelled_order = response.json()

    assert cancelled_order["status"] == "cancelled"
    assert cancelled_order["items"] == order["items"]
    assert cancelled_order["total"] == order["total"]

    # The owner cannot advance a cancelled order.
    response = client.patch(
        f"/orders/{order_id}/status",
        json={"status": "preparing"},
        headers=owner_headers,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"

    # Cancelling the same order again must also fail.
    response = client.post(
        f"/orders/{order_id}/cancel",
        headers=customer_headers,
    )

    assert response.status_code == 409

    # Neither rejected operation may alter the stored order or history.
    response = client.get(
        f"/orders/{order_id}",
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert response.json() == cancelled_order

    # Cancelled orders remain accessible in customer order history.
    response = client.get(
        "/customers/me/orders",
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert cancelled_order in response.json()
