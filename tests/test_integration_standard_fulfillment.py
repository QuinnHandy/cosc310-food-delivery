
"""End-to-end standard fulfillment integration test (#176).

Exercises authentication, cart, checkout, order management,
delivery and reporting through the real HTTP API.

All operations use isolated temporary data.
"""

import pytest


def ok(response, status=200):
    """Check the response status and return its JSON body."""

    assert response.status_code == status, response.text
    return response.json()


def sign_in(client, email, role, user_id):
    """Authenticate a seeded user through the real login endpoint."""

    login = ok(
        client.post(
            "/auth/login",
            json={
                "email": email,
                "password": "Password123!",
            },
        )
    )

    assert login["role"] == role
    assert login["user_id"] == user_id

    return {"Authorization": f"Bearer {login['token']}"}


def test_standard_fulfillment_end_to_end(client):
    """Complete an order from customer checkout to delivery and reporting."""

    # 1. Authenticate each participant through the real API.
    customer = sign_in(
        client, "alice@foodapp.test", "customer", 4
    )
    owner = sign_in(
        client, "owner1@foodapp.test", "restaurant_owner", 2
    )
    driver = sign_in(
        client, "driver1@foodapp.test", "driver", 7
    )
    admin = sign_in(
        client, "admin@foodapp.test", "admin", 1
    )

    # Confirm that the temporary data contains no existing revenue.
    assert ok(
        client.get("/reports/revenue-by-restaurant", headers=admin)
    ) == []

    # 2. Browse the restaurant and its available menu items.
    restaurants = ok(client.get("/restaurants"))
    restaurant = next(r for r in restaurants if r["id"] == 1)

    menu = ok(client.get("/restaurants/1/menu"))

    items = {
        item["id"]: item
        for item in menu["items"]
    }

    assert items[1]["is_available"] is True
    assert items[2]["is_available"] is True

    # 3. Add two distinct menu items to the customer's cart.
    ok(
        client.post(
            "/cart/items",
            json={"menu_item_id": 1, "quantity": 2},
            headers=customer,
        )
    )

    cart = ok(
        client.post(
            "/cart/items",
            json={"menu_item_id": 2, "quantity": 1},
            headers=customer,
        )
    )

    expected_subtotal = round(
        2 * items[1]["price"] + items[2]["price"], 2
    )

    assert cart["restaurant_id"] == restaurant["id"]
    assert cart["subtotal"] == pytest.approx(expected_subtotal)
    assert cart["total"] == pytest.approx(
        expected_subtotal + cart["delivery_fee"]
    )

    assert {
        line["menu_item_id"]: line["quantity"]
        for line in cart["items"]
    } == {1: 2, 2: 1}

    # 4. Complete checkout and verify the order snapshot.
    order = ok(
        client.post("/checkout", headers=customer),
        201,
    )

    order_id = order["id"]

    assert order["status"] == "placed"
    assert order["customer_id"] == 4
    assert order["restaurant_id"] == restaurant["id"]
    assert order["restaurant_name"] == restaurant["name"]
    assert order["delivery_address"] == "123 Main St, Kelowna, BC"

    for field in ("subtotal", "delivery_fee", "total"):
        assert order[field] == pytest.approx(cart[field])

    # Successful checkout must leave the customer with an empty cart.
    empty_cart = ok(client.get("/cart", headers=customer))
    assert empty_cart["items"] == []
    assert empty_cart["total"] == 0

    # Undelivered orders must not contribute to revenue.
    assert ok(
        client.get("/reports/revenue-by-restaurant", headers=admin)
    ) == []

    # 5. The restaurant owner completes the kitchen workflow.
    for status in ("accepted", "preparing", "ready_for_pickup"):
        updated = ok(
            client.patch(
                f"/orders/{order_id}/status",
                json={"status": status},
                headers=owner,
            )
        )

        assert updated["id"] == order_id
        assert updated["status"] == status

    # 6. The restaurant owner creates a delivery for the ready order.
    delivery = ok(
        client.post(
            f"/orders/{order_id}/delivery",
            headers=owner,
        ),
        201,
    )

    delivery_id = delivery["id"]

    assert delivery["order_id"] == order_id
    assert delivery["status"] == "created"
    assert delivery["driver_id"] is None
    assert delivery["delivery_address"] == order["delivery_address"]

    # 7. Assign the delivery to the authenticated driver.
    assigned = ok(
        client.patch(
            f"/deliveries/{delivery_id}/driver",
            json={"driver_id": 7},
            headers=owner,
        )
    )

    assert assigned["status"] == "assigned"
    assert assigned["driver_id"] == 7

    # The assigned driver must be able to see their new delivery.
    driver_deliveries = ok(
        client.get("/deliveries/me", headers=driver)
    )

    assert assigned in driver_deliveries

    # 8. The driver picks up the delivery.
    picked_up = ok(
        client.patch(
            f"/deliveries/{delivery_id}/status",
            json={"status": "picked_up"},
            headers=driver,
        )
    )

    assert picked_up["status"] == "picked_up"

    # Pickup must also advance the associated order.
    in_transit = ok(
        client.get(f"/orders/{order_id}", headers=customer)
    )

    assert in_transit["status"] == "out_for_delivery"

    # Revenue must still exclude the order while it is in transit.
    assert ok(
        client.get("/reports/revenue-by-restaurant", headers=admin)
    ) == []

    # 9. The driver completes the delivery.
    delivered = ok(
        client.patch(
            f"/deliveries/{delivery_id}/status",
            json={"status": "delivered"},
            headers=driver,
        )
    )

    assert delivered["status"] == "delivered"

    # 10. Verify the final persisted order and delivery through HTTP.
    final_order = ok(
        client.get(f"/orders/{order_id}", headers=customer)
    )

    final_delivery = ok(
        client.get(f"/deliveries/{delivery_id}", headers=driver)
    )

    assert final_order["status"] == "delivered"
    assert final_delivery["status"] == "delivered"
    assert final_delivery["order_id"] == order_id
    assert final_delivery["driver_id"] == 7
    assert final_delivery == delivered

    # The customer must also be able to view their completed delivery.
    assert ok(
        client.get(
            f"/orders/{order_id}/delivery",
            headers=customer,
        )
    ) == final_delivery

    # Verify the complete status history and responsible users.
    assert [
        (entry["status"], entry["changed_by"])
        for entry in final_order["status_history"]
    ] == [
        ("placed", 4),
        ("accepted", 2),
        ("preparing", 2),
        ("ready_for_pickup", 2),
        ("out_for_delivery", 7),
        ("delivered", 7),
    ]

    # Fulfillment must not alter the original checkout snapshot.
    for field in order:
        if field not in ("status", "status_history"):
            assert final_order[field] == order[field]

    # The completed order remains visible in customer order history.
    history = ok(
        client.get("/customers/me/orders", headers=customer)
    )

    assert history == [final_order]

    # 11. Verify the admin revenue report includes the delivered order.
    revenue = ok(
        client.get("/reports/revenue-by-restaurant", headers=admin)
    )

    assert revenue == [
        {
            "restaurant_id": restaurant["id"],
            "restaurant_name": restaurant["name"],
            "order_count": 1,
            "revenue": expected_subtotal,
        }
    ]

    # Revenue excludes the delivery fee.
    assert revenue[0]["revenue"] == final_order["subtotal"]

    # 12. Verify the order-status report reflects the completed order.
    counts = ok(
        client.get("/reports/order-status-counts", headers=admin)
    )

    assert counts["total"] == 1
    assert counts["counts"]["delivered"] == 1
    assert sum(counts["counts"].values()) == 1

    # 13. Verify the most-ordered items report includes both items.
    top_items = ok(
        client.get("/reports/top-items", headers=admin)
    )

    assert top_items == [
        {
            "menu_item_id": 1,
            "name": items[1]["name"],
            "restaurant_id": restaurant["id"],
            "restaurant_name": restaurant["name"],
            "total_quantity": 2,
        },
        {
            "menu_item_id": 2,
            "name": items[2]["name"],
            "restaurant_id": restaurant["id"],
            "restaurant_name": restaurant["name"],
            "total_quantity": 1,
        },
    ]
