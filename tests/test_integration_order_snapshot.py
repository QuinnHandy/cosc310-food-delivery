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
