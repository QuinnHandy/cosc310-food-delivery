"""PATCH /orders/{id}/status (#147) and POST /orders/{id}/cancel (#148) through HTTP, on temporary data.

Seed users: admin 1, owner 2 (restaurant 1, Golden Dragon), owner 3 (restaurant 2),
Alice 4, Bob 5.
"""

import pytest

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft


@pytest.fixture
def api(app_data):
    return app_data.client, app_data.headers


@pytest.fixture
def orders(app_data):
    return OrderRepository(app_data.data_dir / "orders.json")


def seed(orders, customer_id=4, restaurant_id=1, status=None):
    """A new order, moved to `status` directly in storage (the rules are tested elsewhere)."""
    order = orders.add(make_draft(customer_id=customer_id).model_copy(update={"restaurant_id": restaurant_id}))
    if status is not None:
        order = orders.update_status(order.id, OrderStatus(status), changed_by=1)
    return order


def patch_status(client, headers, order_id, status):
    return client.patch(f"/orders/{order_id}/status", json={"status": status}, headers=headers)


def cancel(client, headers, order_id):
    return client.post(f"/orders/{order_id}/cancel", headers=headers)


# ---- PATCH /orders/{id}/status: happy path ----


@pytest.mark.parametrize("role", ["restaurant_owner", "admin"])
def test_owner_or_admin_accepts_a_placed_order(api, orders, role):
    client, h = api
    order = seed(orders)
    owner = "owner1" if role == "restaurant_owner" else "admin"
    response = patch_status(client, h[owner], order.id, "accepted")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "accepted"
    assert [(s["status"], s["changed_by"]) for s in body["status_history"]] == [
        ("placed", 4),
        ("accepted", 2 if role == "restaurant_owner" else 1),
    ]


def test_owner_walks_through_the_kitchen_steps(api, orders):
    client, h = api
    order = seed(orders)
    for step in ["accepted", "preparing", "ready_for_pickup"]:
        response = patch_status(client, h["owner1"], order.id, step)
        assert response.status_code == 200
    assert response.json()["status"] == "ready_for_pickup"
    assert len(response.json()["status_history"]) == 4


def test_the_valid_next_step_is_not_refused(api, orders):
    client, h = api
    order = seed(orders)
    assert patch_status(client, h["owner1"], order.id, "accepted").status_code == 200


def test_status_change_returns_the_full_order_shape(api, orders):
    client, h = api
    order = seed(orders)
    body = patch_status(client, h["owner1"], order.id, "accepted").json()
    assert body["id"] == order.id and body["restaurant_name"] == "Golden Dragon"
    assert body["items"][0]["name"] == "Kung Pao Chicken"
    assert "created_at" in body


def test_snapshot_is_unchanged_after_a_status_change(api, orders):
    client, h = api
    order = seed(orders)
    before = order.model_dump(mode="json", exclude={"status", "status_history"})
    patch_status(client, h["owner1"], order.id, "accepted")
    after = client.get(f"/orders/{order.id}", headers=h["customer"]).json()
    assert {k: v for k, v in after.items() if k not in ("status", "status_history")} == before


# ---- PATCH: body validation (422) ----


@pytest.mark.parametrize("status", ["out_for_delivery", "delivered", "cancelled", "teleported", "", None])
def test_status_outside_the_kitchen_steps_is_422(api, orders, status):
    client, h = api
    order = seed(orders, status="accepted")
    response = patch_status(client, h["owner1"], order.id, status)
    assert response.status_code == 422
    assert client.get(f"/orders/{order.id}", headers=h["customer"]).json()["status"] == "accepted"


def test_extra_fields_in_the_body_are_422(api, orders):
    client, h = api
    order = seed(orders)
    response = client.patch(
        f"/orders/{order.id}/status", json={"status": "accepted", "changed_by": 99}, headers=h["owner1"]
    )
    assert response.status_code == 422


def test_missing_body_is_422(api, orders):
    client, h = api
    order = seed(orders)
    assert client.patch(f"/orders/{order.id}/status", headers=h["owner1"]).status_code == 422


# ---- PATCH: 409 for skipped or reversed steps ----


@pytest.mark.parametrize(
    "current, new",
    [("placed", "preparing"), ("placed", "ready_for_pickup"), ("preparing", "accepted"), ("accepted", "accepted")],
)
def test_skipped_or_reversed_step_is_409_naming_both_statuses(api, orders, current, new):
    client, h = api
    order = seed(orders, status=current)
    response = patch_status(client, h["owner1"], order.id, new)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert f"'{current}'" in detail and f"'{new}'" in detail
    assert response.json()["code"] == "conflict"


def test_a_change_to_a_final_order_is_409_for_the_owner(api, orders):
    client, h = api
    order = seed(orders, status="cancelled")
    assert patch_status(client, h["owner1"], order.id, "accepted").status_code == 409


# ---- PATCH: 403 and 404 ----


def test_customer_cannot_patch_status(api, orders):
    client, h = api
    order = seed(orders)
    assert patch_status(client, h["customer"], order.id, "accepted").status_code == 403


def test_owner_of_another_restaurant_is_403(api, orders):
    client, h = api
    order = seed(orders, restaurant_id=1)
    response = patch_status(client, h["owner2"], order.id, "accepted")
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_owner_of_another_restaurant_gets_403_not_409_on_a_delivered_order(api, orders):
    client, h = api
    order = seed(orders, restaurant_id=1, status="delivered")
    response = patch_status(client, h["owner2"], order.id, "accepted")
    assert response.status_code == 403
    assert "delivered" not in response.json()["detail"]


def test_unknown_order_is_404(api):
    client, h = api
    assert patch_status(client, h["owner1"], 99, "accepted").status_code == 404


def test_no_token_is_401(api, orders):
    client, _ = api
    order = seed(orders)
    assert client.patch(f"/orders/{order.id}/status", json={"status": "accepted"}).status_code == 401


# ---- POST /orders/{id}/cancel ----


@pytest.mark.parametrize("current", ["placed", "accepted"])
def test_customer_cancels_their_own_eligible_order(api, orders, current):
    client, h = api
    order = seed(orders, status=current if current != "placed" else None)
    response = cancel(client, h["customer"], order.id)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["status_history"][-1]["changed_by"] == 4
    assert body["items"][0]["name"] == "Kung Pao Chicken"  # snapshot still there


def test_owner_of_the_restaurant_can_cancel(api, orders):
    client, h = api
    order = seed(orders, status="accepted")
    response = cancel(client, h["owner1"], order.id)
    assert response.status_code == 200
    assert response.json()["status_history"][-1]["changed_by"] == 2


def test_admin_can_cancel_any_eligible_order(api, orders):
    client, h = api
    order = seed(orders)
    assert cancel(client, h["admin"], order.id).status_code == 200


@pytest.mark.parametrize("current", ["preparing", "ready_for_pickup", "out_for_delivery", "delivered", "cancelled"])
def test_cancelling_an_ineligible_order_is_409(api, orders, current):
    client, h = api
    order = seed(orders, status=current)
    response = cancel(client, h["customer"], order.id)
    assert response.status_code == 409
    assert f"'{current}'" in response.json()["detail"] and "'cancelled'" in response.json()["detail"]


def test_bob_cancelling_alices_delivered_order_is_403_not_409(api, orders):
    client, h = api
    order = seed(orders, customer_id=4, status="delivered")
    response = cancel(client, h["customer2"], order.id)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert "delivered" not in response.json()["detail"]
    assert client.get(f"/orders/{order.id}", headers=h["customer"]).json()["status"] == "delivered"


def test_customer_cannot_cancel_another_customers_placed_order(api, orders):
    client, h = api
    order = seed(orders, customer_id=4)
    assert cancel(client, h["customer2"], order.id).status_code == 403


def test_owner_of_another_restaurant_cannot_cancel(api, orders):
    client, h = api
    order = seed(orders, restaurant_id=1)
    assert cancel(client, h["owner2"], order.id).status_code == 403


def test_cancel_unknown_order_is_404(api):
    client, h = api
    assert cancel(client, h["customer"], 99).status_code == 404


def test_cancel_without_a_token_is_401(api, orders):
    client, _ = api
    order = seed(orders)
    assert client.post(f"/orders/{order.id}/cancel").status_code == 401


def test_cancelled_order_is_still_returned_by_view_and_history(api, orders):
    client, h = api
    order = seed(orders)
    cancel(client, h["customer"], order.id)
    viewed = client.get(f"/orders/{order.id}", headers=h["customer"]).json()
    listed = client.get("/customers/me/orders", headers=h["customer"]).json()
    assert viewed["status"] == "cancelled" and viewed["items"][0]["name"] == "Kung Pao Chicken"
    assert [o["status"] for o in listed] == ["cancelled"]
