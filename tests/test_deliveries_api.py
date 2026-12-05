"""Delivery endpoints (#153-#157) through HTTP, on temporary data.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4, Bob 5,
Carol 6 (deactivated), driver1 7, driver2 8. Every order here is Alice's, from restaurant 1.
"""

import pytest

from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order import OrderStatus
from app.schemas.user import UserUpdate
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft

S = OrderStatus


@pytest.fixture
def api(app_data):
    return app_data.client, app_data.headers


@pytest.fixture
def orders(app_data):
    return OrderRepository(app_data.data_dir / "orders.json")


def seed(orders, status=S.ready_for_pickup, restaurant_id=1):
    """A new order for Alice, moved to `status` directly in storage."""
    order = orders.add(make_draft().model_copy(update={"restaurant_id": restaurant_id}))
    if status != S.placed:
        order = orders.update_status(order.id, status, changed_by=1)
    return order


def create(client, headers, order_id):
    return client.post(f"/orders/{order_id}/delivery", headers=headers)


def assign(client, headers, delivery_id, driver_id=7):
    return client.patch(
        f"/deliveries/{delivery_id}/driver", json={"driver_id": driver_id}, headers=headers
    )


def progress(client, headers, delivery_id, status):
    return client.patch(
        f"/deliveries/{delivery_id}/status", json={"status": status}, headers=headers
    )


@pytest.fixture
def assigned(api, orders):
    """A delivery for a ready order, assigned to driver1. Returns (order, delivery JSON)."""
    client, h = api
    order = seed(orders)
    delivery = create(client, h["owner1"], order.id).json()
    return order, assign(client, h["owner1"], delivery["id"]).json()


# ---- #153: create ----


@pytest.mark.parametrize("who", ["owner1", "admin"])
def test_owner_or_admin_creates_a_delivery_for_a_ready_order(api, orders, who):
    client, h = api
    order = seed(orders)
    response = create(client, h[who], order.id)
    assert response.status_code == 201
    body = response.json()
    assert body["order_id"] == order.id
    assert body["status"] == "created"
    assert body["driver_id"] is None
    assert body["delivery_address"] == "123 Main St, Kelowna, BC"


def test_address_comes_from_the_order_snapshot_not_the_profile(api, orders):
    client, h = api
    order = seed(orders)
    client.patch("/customers/me", json={"delivery_address": "9 New Rd"}, headers=h["customer"])
    body = create(client, h["owner1"], order.id).json()
    assert body["delivery_address"] == order.delivery_address


@pytest.mark.parametrize("who", ["owner2", "customer", "driver1"])
def test_others_cannot_create_a_delivery(api, orders, who):
    client, h = api
    order = seed(orders)
    response = create(client, h[who], order.id)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_other_restaurants_owner_gets_403_not_409(api, orders):
    client, h = api
    order = seed(orders, status=S.placed)
    assert create(client, h["owner2"], order.id).status_code == 403


@pytest.mark.parametrize("status", [S.placed, S.preparing, S.out_for_delivery, S.cancelled])
def test_order_not_ready_is_409(api, orders, status):
    client, h = api
    order = seed(orders, status=status)
    response = create(client, h["owner1"], order.id)
    assert response.status_code == 409
    assert "ready_for_pickup" in response.json()["detail"]


def test_second_active_delivery_is_409(api, orders):
    client, h = api
    order = seed(orders)
    assert create(client, h["owner1"], order.id).status_code == 201
    response = create(client, h["owner1"], order.id)
    assert response.status_code == 409
    assert "active delivery" in response.json()["detail"]


def test_create_for_unknown_order_is_404(api):
    client, h = api
    assert create(client, h["admin"], 999).status_code == 404


# ---- #154: assign ----


@pytest.mark.parametrize("who", ["owner1", "admin"])
def test_owner_or_admin_assigns_a_driver(api, orders, who):
    client, h = api
    order = seed(orders)
    delivery = create(client, h["owner1"], order.id).json()
    response = assign(client, h[who], delivery["id"], 7)
    assert response.status_code == 200
    assert (response.json()["driver_id"], response.json()["status"]) == (7, "assigned")


def test_reassigning_an_assigned_delivery_replaces_the_driver(api, assigned):
    client, h = api
    _, delivery = assigned
    response = assign(client, h["admin"], delivery["id"], 8)
    assert response.status_code == 200
    assert response.json()["driver_id"] == 8


@pytest.mark.parametrize("who", ["owner2", "customer", "driver1"])
def test_others_cannot_assign(api, assigned, who):
    client, h = api
    _, delivery = assigned
    assert assign(client, h[who], delivery["id"], 8).status_code == 403


@pytest.mark.parametrize("driver_id", [4, 2, 999])  # a customer, an owner, nobody
def test_assigning_someone_who_is_not_a_driver_is_422(api, assigned, driver_id):
    client, h = api
    _, delivery = assigned
    response = assign(client, h["admin"], delivery["id"], driver_id)
    assert response.status_code == 422
    assert "not an active driver" in response.json()["detail"]


def test_assigning_a_deactivated_driver_is_422(api, assigned, app_data):
    client, h = api
    _, delivery = assigned
    users = UserRepository(
        app_data.data_dir / "users.json", RestaurantRepository(app_data.data_dir / "restaurants.json")
    )
    users.update(8, UserUpdate(is_active=False))
    assert assign(client, h["admin"], delivery["id"], 8).status_code == 422


def test_assigning_after_pickup_is_409(api, assigned):
    client, h = api
    _, delivery = assigned
    assert progress(client, h["driver1"], delivery["id"], "picked_up").status_code == 200
    response = assign(client, h["admin"], delivery["id"], 8)
    assert response.status_code == 409
    assert "'picked_up'" in response.json()["detail"]


def test_assigning_an_unknown_delivery_is_404(api):
    client, h = api
    assert assign(client, h["admin"], 999).status_code == 404


# ---- #155: view ----


@pytest.mark.parametrize("who", ["customer", "owner1", "driver1", "admin"])
def test_allowed_users_see_the_delivery_both_ways(api, assigned, who):
    client, h = api
    order, delivery = assigned
    by_id = client.get(f"/deliveries/{delivery['id']}", headers=h[who])
    by_order = client.get(f"/orders/{order.id}/delivery", headers=h[who])
    assert by_id.status_code == by_order.status_code == 200
    assert by_id.json() == by_order.json() == delivery


@pytest.mark.parametrize("who", ["customer2", "owner2", "driver2"])
def test_others_cannot_see_the_delivery(api, assigned, who):
    client, h = api
    order, delivery = assigned
    assert client.get(f"/deliveries/{delivery['id']}", headers=h[who]).status_code == 403
    assert client.get(f"/orders/{order.id}/delivery", headers=h[who]).status_code == 403


def test_unknown_delivery_is_404(api):
    client, h = api
    assert client.get("/deliveries/999", headers=h["admin"]).status_code == 404


def test_order_without_a_delivery_is_404(api, orders):
    client, h = api
    order = seed(orders)
    response = client.get(f"/orders/{order.id}/delivery", headers=h["customer"])
    assert response.status_code == 404
    assert "has no delivery" in response.json()["detail"]


def test_unknown_order_delivery_is_404(api):
    client, h = api
    assert client.get("/orders/999/delivery", headers=h["admin"]).status_code == 404


def test_driver_lists_only_their_own_deliveries_newest_first(api, orders):
    client, h = api
    ids = []
    for driver_id in (7, 8, 7):
        order = seed(orders)
        delivery = create(client, h["owner1"], order.id).json()
        assign(client, h["owner1"], delivery["id"], driver_id)
        ids.append((delivery["id"], driver_id))
    mine = client.get("/deliveries/me", headers=h["driver1"])
    assert mine.status_code == 200
    assert [d["id"] for d in mine.json()] == [ids[2][0], ids[0][0]]
    assert client.get("/deliveries/me", headers=h["driver2"]).json()[0]["id"] == ids[1][0]


def test_driver_with_no_deliveries_gets_an_empty_list(api):
    client, h = api
    response = client.get("/deliveries/me", headers=h["driver2"])
    assert (response.status_code, response.json()) == (200, [])


@pytest.mark.parametrize("who", ["customer", "owner1", "admin"])
def test_only_drivers_have_a_delivery_list(api, who):
    client, h = api
    assert client.get("/deliveries/me", headers=h[who]).status_code == 403


# ---- #156, #157: progress ----


def test_driver_picks_up_and_delivers_moving_the_order_with_it(api, assigned, orders):
    client, h = api
    order, delivery = assigned

    picked = progress(client, h["driver1"], delivery["id"], "picked_up")
    assert picked.status_code == 200
    assert picked.json()["status"] == "picked_up"
    assert orders.get_by_id(order.id).status == S.out_for_delivery

    done = progress(client, h["driver1"], delivery["id"], "delivered")
    assert done.status_code == 200
    assert done.json()["status"] == "delivered"
    final = client.get(f"/orders/{order.id}", headers=h["customer"]).json()
    assert final["status"] == "delivered"
    assert [(s["status"], s["changed_by"]) for s in final["status_history"]][-2:] == [
        ("out_for_delivery", 7),
        ("delivered", 7),
    ]


def test_delivered_order_keeps_its_original_snapshot(api, assigned, orders):
    client, h = api
    order, delivery = assigned
    progress(client, h["driver1"], delivery["id"], "picked_up")
    progress(client, h["driver1"], delivery["id"], "delivered")
    final = orders.get_by_id(order.id)
    snapshot = set(order.model_dump()) - {"status", "status_history"}
    assert final.model_dump(include=snapshot) == order.model_dump(include=snapshot)


def test_admin_can_progress_a_delivery(api, assigned):
    client, h = api
    _, delivery = assigned
    assert progress(client, h["admin"], delivery["id"], "picked_up").status_code == 200
    assert progress(client, h["admin"], delivery["id"], "delivered").status_code == 200


@pytest.mark.parametrize("who", ["driver2", "owner1", "customer"])
def test_only_the_assigned_driver_or_admin_may_progress(api, assigned, orders, who):
    client, h = api
    order, delivery = assigned
    response = progress(client, h[who], delivery["id"], "picked_up")
    assert response.status_code == 403
    assert orders.get_by_id(order.id).status == S.ready_for_pickup


def test_another_driver_gets_403_not_409(api, assigned):
    client, h = api
    _, delivery = assigned
    response = progress(client, h["driver2"], delivery["id"], "delivered")  # invalid step too
    assert response.status_code == 403
    assert "'assigned'" not in response.json()["detail"]


@pytest.mark.parametrize(
    "steps, bad",
    [
        ([], "delivered"),  # assigned -> delivered skips pickup
        ([], "assigned"),
        ([], "created"),
        (["picked_up"], "picked_up"),
        (["picked_up", "delivered"], "picked_up"),
        (["picked_up", "delivered"], "delivered"),
        ([], "cancelled"),
    ],
)
def test_invalid_steps_are_409_and_change_nothing(api, assigned, orders, steps, bad):
    client, h = api
    order, delivery = assigned
    for step in steps:
        assert progress(client, h["driver1"], delivery["id"], step).status_code == 200
    before_order = orders.get_by_id(order.id)
    before = client.get(f"/deliveries/{delivery['id']}", headers=h["admin"]).json()
    response = progress(client, h["driver1"], delivery["id"], bad)
    assert response.status_code == 409
    assert client.get(f"/deliveries/{delivery['id']}", headers=h["admin"]).json() == before
    assert orders.get_by_id(order.id) == before_order


def test_created_to_delivered_is_409_for_admin(api, orders):
    client, h = api
    order = seed(orders)
    delivery = create(client, h["owner1"], order.id).json()
    response = progress(client, h["admin"], delivery["id"], "delivered")
    assert response.status_code == 409
    assert "'created'" in response.json()["detail"]


def test_pickup_without_a_driver_is_409(api, orders):
    client, h = api
    order = seed(orders)
    delivery = create(client, h["owner1"], order.id).json()
    assert progress(client, h["admin"], delivery["id"], "picked_up").status_code == 409


def test_unknown_status_is_422(api, assigned):
    client, h = api
    _, delivery = assigned
    assert progress(client, h["driver1"], delivery["id"], "teleported").status_code == 422


def test_progressing_an_unknown_delivery_is_404(api):
    client, h = api
    assert progress(client, h["admin"], 999, "picked_up").status_code == 404


def test_order_delivery_still_shows_a_finished_delivery(api, assigned):
    client, h = api
    order, delivery = assigned
    progress(client, h["driver1"], delivery["id"], "picked_up")
    progress(client, h["driver1"], delivery["id"], "delivered")
    response = client.get(f"/orders/{order.id}/delivery", headers=h["customer"])
    assert response.json()["status"] == "delivered"


def test_driver_still_cannot_use_the_owner_status_endpoint(api, assigned):
    client, h = api
    order, _ = assigned
    response = client.patch(
        f"/orders/{order.id}/status", json={"status": "ready_for_pickup"}, headers=h["driver1"]
    )
    assert response.status_code == 403

def test_driver_assignment_rejects_extra_fields(
    api, assigned, app_data
):
    """Reject unexpected fields during driver assignment (#169)."""

    client, h = api
    _, delivery = assigned

    delivery_file = app_data.data_dir / "deliveries.json"
    before = delivery_file.read_bytes()

    response = client.patch(
        f"/deliveries/{delivery['id']}/driver",
        json={"driver_id": 8, "status": "delivered"},
        headers=h["owner1"],
    )

    assert response.status_code == 422

    # The rejected request must not change the stored delivery.
    assert delivery_file.read_bytes() == before


def test_delivery_status_rejects_extra_fields(
    api, assigned, app_data
):
    """Reject unexpected fields during delivery progress (#169)."""

    client, h = api
    _, delivery = assigned

    delivery_file = app_data.data_dir / "deliveries.json"
    order_file = app_data.data_dir / "orders.json"

    before_delivery = delivery_file.read_bytes()
    before_order = order_file.read_bytes()

    response = client.patch(
        f"/deliveries/{delivery['id']}/status",
        json={"status": "picked_up", "driver_id": 8},
        headers=h["driver1"],
    )

    assert response.status_code == 422

    # Neither the delivery nor its associated order may change.
    assert delivery_file.read_bytes() == before_delivery
    assert order_file.read_bytes() == before_order