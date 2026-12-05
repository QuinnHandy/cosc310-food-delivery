"""Integration test (#163): an order stays exactly as it was at checkout after the restaurant, the
menu and the customer's profile change.

Through the real HTTP API only, on a temporary copy of data/ (tests/app_data_helpers.py).
Seed data: Alice ("customer", user 4) is "Alice Smith", phone 250-555-0101, address
123 Main St, Kelowna, BC. Restaurant 1 is "Golden Dragon", owned by "owner1", with item 1
Kung Pao Chicken ($15.50) and item 2 Vegetable Spring Rolls ($7.00).
"""

from app_data_helpers import app_data  # noqa: F401  (pytest fixture)


def place_order(client, customer):
    client.post("/cart/items", json={"menu_item_id": 1, "quantity": 2}, headers=customer)
    client.post("/cart/items", json={"menu_item_id": 2, "quantity": 1}, headers=customer)
    response = client.post("/checkout", headers=customer)
    assert response.status_code == 201
    return response.json()


def change_everything_after_checkout(client, h):
    """The owner renames the restaurant and edits both items; Alice changes her profile."""
    assert client.patch("/restaurants/1", json={"name": "Golden Palace"}, headers=h["owner1"]).status_code == 200
    changes = {"name": "Renamed item", "price": 99.0, "description": "New description"}
    assert client.patch("/restaurants/1/menu/items/1", json=changes, headers=h["owner1"]).status_code == 200
    assert client.delete("/restaurants/1/menu/items/2", headers=h["owner1"]).status_code == 204
    profile = {"name": "Alice Jones", "phone": "250-555-9999", "delivery_address": "1 New Street, Vernon, BC"}
    assert client.patch("/customers/me", json=profile, headers=h["customer"]).status_code == 200


def test_new_order_records_the_customer_name_and_phone(app_data):
    client, h = app_data.client, app_data.headers
    order = place_order(client, h["customer"])
    assert order["customer_name"] == "Alice Smith"
    assert order["customer_phone"] == "250-555-0101"
    assert order["restaurant_name"] == "Golden Dragon"
    assert order["delivery_address"] == "123 Main St, Kelowna, BC"


def test_viewing_one_order_returns_the_snapshot_after_everything_changes(app_data):
    client, h = app_data.client, app_data.headers
    placed = place_order(client, h["customer"])
    change_everything_after_checkout(client, h)

    fetched = client.get(f"/orders/{placed['id']}", headers=h["customer"])
    assert fetched.status_code == 200
    assert fetched.json() == placed


def test_order_lists_return_the_snapshot_after_everything_changes(app_data):
    client, h = app_data.client, app_data.headers
    placed = place_order(client, h["customer"])
    change_everything_after_checkout(client, h)

    mine = client.get("/customers/me/orders", headers=h["customer"]).json()
    assert mine == [placed]
    for_admin = client.get("/customers/4/orders", headers=h["admin"]).json()
    assert for_admin == [placed]


def test_the_snapshot_fields_are_the_old_values_not_the_new_ones(app_data):
    client, h = app_data.client, app_data.headers
    placed = place_order(client, h["customer"])
    change_everything_after_checkout(client, h)

    order = client.get(f"/orders/{placed['id']}", headers=h["customer"]).json()
    assert order["restaurant_name"] == "Golden Dragon"
    assert (order["customer_name"], order["customer_phone"]) == ("Alice Smith", "250-555-0101")
    assert order["delivery_address"] == "123 Main St, Kelowna, BC"
    assert [(l["name"], l["unit_price"], l["quantity"], l["line_total"]) for l in order["items"]] == [
        ("Kung Pao Chicken", 15.5, 2, 31.0),
        ("Vegetable Spring Rolls", 7.0, 1, 7.0),
    ]
    assert (order["subtotal"], order["total"]) == (38.0, placed["total"])


def test_historical_integrity_across_orders_and_reports(app_data):
    """Completed orders and reports preserve historical snapshots (#178)."""

    client, h = app_data.client, app_data.headers

    # 1. Place an order using the original menu and customer details.
    placed = place_order(client, h["customer"])
    order_id = placed["id"]

    assert placed["restaurant_name"] == "Golden Dragon"
    assert placed["customer_name"] == "Alice Smith"
    assert placed["delivery_address"] == "123 Main St, Kelowna, BC"
    assert placed["subtotal"] == 38.0

    # 2. Complete the restaurant's kitchen workflow.
    for status in ("accepted", "preparing", "ready_for_pickup"):
        response = client.patch(
            f"/orders/{order_id}/status",
            json={"status": status},
            headers=h["owner1"],
        )

        assert response.status_code == 200
        assert response.json()["status"] == status

    # 3. Create a delivery and assign a driver.
    response = client.post(
        f"/orders/{order_id}/delivery",
        headers=h["owner1"],
    )

    assert response.status_code == 201
    delivery_id = response.json()["id"]

    response = client.patch(
        f"/deliveries/{delivery_id}/driver",
        json={"driver_id": 7},
        headers=h["owner1"],
    )

    assert response.status_code == 200
    assert response.json()["status"] == "assigned"

    # 4. Complete the delivery through the driver's API.
    for status in ("picked_up", "delivered"):
        response = client.patch(
            f"/deliveries/{delivery_id}/status",
            json={"status": status},
            headers=h["driver1"],
        )

        assert response.status_code == 200
        assert response.json()["status"] == status

    # 5. Capture the completed order and delivery snapshots.
    response = client.get(
        f"/orders/{order_id}",
        headers=h["customer"],
    )

    assert response.status_code == 200
    original_order = response.json()
    assert original_order["status"] == "delivered"

    response = client.get(
        f"/deliveries/{delivery_id}",
        headers=h["driver1"],
    )

    assert response.status_code == 200
    original_delivery = response.json()
    assert original_delivery["status"] == "delivered"

    # 6. Capture all reports before changing the live records.
    report_paths = (
        "/reports/revenue-by-restaurant",
        "/reports/top-items",
        "/reports/order-status-counts",
    )

    original_reports = {}

    for path in report_paths:
        response = client.get(path, headers=h["admin"])
        assert response.status_code == 200
        original_reports[path] = response.json()

    # Verify that the revenue report uses the original subtotal.
    assert original_reports["/reports/revenue-by-restaurant"] == [
        {
            "restaurant_id": 1,
            "restaurant_name": "Golden Dragon",
            "order_count": 1,
            "revenue": 38.0,
        }
    ]

    # Verify both original menu items appear in the popularity report.
    assert original_reports["/reports/top-items"] == [
        {
            "menu_item_id": 1,
            "name": "Kung Pao Chicken",
            "restaurant_id": 1,
            "restaurant_name": "Golden Dragon",
            "total_quantity": 2,
        },
        {
            "menu_item_id": 2,
            "name": "Vegetable Spring Rolls",
            "restaurant_id": 1,
            "restaurant_name": "Golden Dragon",
            "total_quantity": 1,
        },
    ]

    # Capture persisted historical records before modifying live data.
    order_file = app_data.data_dir / "orders.json"
    delivery_file = app_data.data_dir / "deliveries.json"

    stored_orders_before = order_file.read_bytes()
    stored_deliveries_before = delivery_file.read_bytes()

    # 7. Change the current restaurant, menu and customer profile.
    change_everything_after_checkout(client, h)

    # Confirm that the live restaurant really was renamed.
    response = client.get("/restaurants/1")
    assert response.status_code == 200
    assert response.json()["name"] == "Golden Palace"

    # Confirm that the menu price changed and item 2 was deactivated.
    response = client.get("/restaurants/1/menu")
    assert response.status_code == 200

    current_menu = {
        item["id"]: item
        for item in response.json()["items"]
    }

    assert current_menu[1]["price"] == 99.0
    assert current_menu[1]["name"] == "Renamed item"
    assert 2 not in current_menu

    # Confirm that the customer's current profile changed.
    response = client.get(
        "/customers/me",
        headers=h["customer"],
    )

    assert response.status_code == 200
    profile = response.json()

    assert profile["name"] == "Alice Jones"
    assert profile["delivery_address"] == "1 New Street, Vernon, BC"

    # 8. Historical orders must remain unchanged for every viewer.
    for role in ("customer", "owner1", "admin"):
        response = client.get(
            f"/orders/{order_id}",
            headers=h[role],
        )

        assert response.status_code == 200
        assert response.json() == original_order

    # Verify the customer still sees the original order in history.
    response = client.get(
        "/customers/me/orders",
        headers=h["customer"],
    )

    assert response.status_code == 200
    assert response.json() == [original_order]

    # Verify the restaurant owner sees the same historical order.
    response = client.get(
        "/restaurants/1/orders",
        headers=h["owner1"],
    )

    assert response.status_code == 200
    assert response.json() == [original_order]

    # 9. The delivery must retain the original delivery address.
    response = client.get(
        f"/deliveries/{delivery_id}",
        headers=h["driver1"],
    )

    assert response.status_code == 200
    assert response.json() == original_delivery
    assert response.json()["delivery_address"] == placed["delivery_address"]

    # 10. All historical reports must remain identical.
    for path in report_paths:
        response = client.get(path, headers=h["admin"])

        assert response.status_code == 200
        assert response.json() == original_reports[path]

    # 11. Ensure the stored historical records were never rewritten.
    assert order_file.read_bytes() == stored_orders_before
    assert delivery_file.read_bytes() == stored_deliveries_before
