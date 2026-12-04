"""PATCH /orders/{order_id}/status (#147) through HTTP, on temporary data.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4, Bob 5,
Carol 6 (deactivated). Every order here is Alice's, from restaurant 1 (Golden Dragon).
"""

import pytest

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft

S = OrderStatus


def order_in(app_data, status: OrderStatus = S.placed, restaurant_id: int = 1):
    """Saves a new order straight at `status`, skipping the rules."""
    repo = OrderRepository(app_data.data_dir / "orders.json")
    order = repo.add(make_draft(customer_id=4, restaurant_id=restaurant_id))
    if status != S.placed:
        order = repo.update_status(order.id, status, changed_by=1)
    return order


def stored(app_data, order_id: int):
    return OrderRepository(app_data.data_dir / "orders.json").get_by_id(order_id)


def advance(app_data, order_id, status, who="owner1"):
    return app_data.client.patch(
        f"/orders/{order_id}/status", json={"status": status}, headers=app_data.headers[who]
    )


# ---- the happy path ----


@pytest.mark.parametrize(
    "current, new",
    [(S.placed, S.accepted), (S.accepted, S.preparing), (S.preparing, S.ready_for_pickup)],
    ids=lambda value: value.value,
)
@pytest.mark.parametrize("who", ["owner1", "admin"])
def test_owner_and_admin_can_make_each_step(app_data, current, new, who):
    order = order_in(app_data, current)
    response = advance(app_data, order.id, new.value, who)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == order.id and body["status"] == new.value


def test_the_change_is_saved_with_who_and_when(app_data):
    order = order_in(app_data)
    advance(app_data, order.id, "accepted", "owner1")
    saved = stored(app_data, order.id)
    assert saved.status == S.accepted
    assert [(h.status, h.changed_by) for h in saved.status_history] == [
        (S.placed, 4),
        (S.accepted, 2),
    ]
    assert saved.status_history[-1].changed_at.tzinfo is not None


def test_whole_kitchen_path_through_the_api_builds_the_history(app_data):
    order = order_in(app_data)
    for status in ("accepted", "preparing", "ready_for_pickup"):
        assert advance(app_data, order.id, status).status_code == 200
    saved = stored(app_data, order.id)
    assert saved.status == S.ready_for_pickup
    assert [h.status for h in saved.status_history] == [
        S.placed, S.accepted, S.preparing, S.ready_for_pickup,
    ]


def test_response_is_the_full_order_with_history(app_data):
    order = order_in(app_data)
    body = advance(app_data, order.id, "accepted").json()
    assert body["restaurant_name"] == "Golden Dragon"
    assert body["items"][0]["name"] == "Kung Pao Chicken"
    assert [h["status"] for h in body["status_history"]] == ["placed", "accepted"]


def test_only_status_and_history_change(app_data):
    order = order_in(app_data)
    advance(app_data, order.id, "accepted")
    saved = stored(app_data, order.id)
    snapshot = set(order.model_dump()) - {"status", "status_history"}
    assert saved.model_dump(include=snapshot) == order.model_dump(include=snapshot)


def test_other_orders_are_untouched(app_data):
    first, second = order_in(app_data), order_in(app_data)
    advance(app_data, first.id, "accepted")
    assert stored(app_data, second.id) == second


def test_customer_sees_the_new_status(app_data):
    order = order_in(app_data)
    advance(app_data, order.id, "accepted")
    h = app_data.headers["customer"]
    one = app_data.client.get(f"/orders/{order.id}", headers=h).json()
    mine = app_data.client.get("/customers/me/orders", headers=h).json()
    assert one["status"] == "accepted"
    assert mine[0]["status"] == "accepted"


def test_owner_filter_list_follows_the_new_status(app_data):
    order = order_in(app_data)
    advance(app_data, order.id, "accepted")
    h = app_data.headers["owner1"]
    accepted = app_data.client.get("/restaurants/1/orders?status=accepted", headers=h).json()
    placed = app_data.client.get("/restaurants/1/orders?status=placed", headers=h).json()
    assert [o["id"] for o in accepted] == [order.id]
    assert placed == []


# ---- 409: not the next step ----

CONFLICTS = [
    (S.placed, "preparing"),  # skips a step
    (S.placed, "ready_for_pickup"),  # skips two steps
    (S.accepted, "ready_for_pickup"),  # skips a step
    (S.accepted, "accepted"),  # no change
    (S.preparing, "accepted"),  # backwards
    (S.ready_for_pickup, "preparing"),  # backwards
    (S.ready_for_pickup, "accepted"),  # nothing left on the kitchen path
    (S.out_for_delivery, "accepted"),  # already with the driver
    (S.delivered, "accepted"),  # final
    (S.cancelled, "accepted"),  # final
    (S.placed, "placed"),  # no change
    (S.placed, "cancelled"),  # cancelling has its own endpoint
    (S.accepted, "cancelled"),  # cancelling has its own endpoint
    (S.ready_for_pickup, "out_for_delivery"),  # delivery workflow
    (S.out_for_delivery, "delivered"),  # delivery workflow
    (S.preparing, "placed"),  # backwards
]


@pytest.mark.parametrize(
    "current, new", CONFLICTS, ids=[f"{c.value}->{n}" for c, n in CONFLICTS]
)
@pytest.mark.parametrize("who", ["owner1", "admin"])
def test_a_step_that_is_not_next_is_409_and_saves_nothing(app_data, current, new, who):
    order = order_in(app_data, current)
    response = advance(app_data, order.id, new, who)
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "conflict"
    assert f"'{current.value}'" in body["detail"] and f"'{new}'" in body["detail"]
    assert stored(app_data, order.id) == order


# ---- 422: not an order status at all ----


@pytest.mark.parametrize("status", ["shipped", "", None, 3])
def test_unknown_statuses_are_422(app_data, status):
    order = order_in(app_data)
    response = advance(app_data, order.id, status)
    assert response.status_code == 422
    assert stored(app_data, order.id) == order


@pytest.mark.parametrize("status", ["placed", "cancelled", "out_for_delivery", "delivered"])
def test_statuses_this_endpoint_does_not_set_are_409_not_422(app_data, status):
    order = order_in(app_data)
    response = advance(app_data, order.id, status)
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"
    assert stored(app_data, order.id) == order


def test_unknown_order_with_a_status_not_set_here_is_404(app_data):
    assert advance(app_data, 99, "delivered").status_code == 404


def test_customer_with_a_status_not_set_here_is_403(app_data):
    order = order_in(app_data)
    assert advance(app_data, order.id, "cancelled", "customer").status_code == 403


def test_missing_body_is_422(app_data):
    order = order_in(app_data)
    response = app_data.client.patch(
        f"/orders/{order.id}/status", headers=app_data.headers["owner1"]
    )
    assert response.status_code == 422


def test_missing_status_field_is_422(app_data):
    order = order_in(app_data)
    response = app_data.client.patch(
        f"/orders/{order.id}/status", json={}, headers=app_data.headers["owner1"]
    )
    assert response.status_code == 422


def test_unknown_extra_field_is_422(app_data):
    order = order_in(app_data)
    response = app_data.client.patch(
        f"/orders/{order.id}/status",
        json={"status": "accepted", "total": 0},
        headers=app_data.headers["owner1"],
    )
    assert response.status_code == 422
    assert stored(app_data, order.id) == order


def test_order_id_must_be_an_integer(app_data):
    response = app_data.client.patch(
        "/orders/abc/status", json={"status": "accepted"}, headers=app_data.headers["owner1"]
    )
    assert response.status_code == 422


# ---- 404 ----


@pytest.mark.parametrize("who", ["owner1", "admin"])
def test_unknown_order_is_404(app_data, who):
    response = advance(app_data, 99, "accepted", who)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


# ---- 403: wrong user ----


@pytest.mark.parametrize("who", ["customer", "customer2", "deactivated"])
def test_customers_cannot_advance_an_order(app_data, who):
    order = order_in(app_data)
    response = advance(app_data, order.id, "accepted", who)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert stored(app_data, order.id) == order


def test_owner_of_another_restaurant_is_403_and_nothing_is_saved(app_data):
    order = order_in(app_data, restaurant_id=1)
    response = advance(app_data, order.id, "accepted", "owner2")
    assert response.status_code == 403
    assert stored(app_data, order.id) == order


def test_owner_can_advance_only_their_own_restaurants_orders(app_data):
    mine, theirs = order_in(app_data, restaurant_id=1), order_in(app_data, restaurant_id=2)
    assert advance(app_data, mine.id, "accepted", "owner1").status_code == 200
    assert advance(app_data, theirs.id, "accepted", "owner1").status_code == 403
    assert advance(app_data, theirs.id, "accepted", "owner2").status_code == 200


# ---- 401 ----


def test_without_a_token_is_401(app_data):
    order = order_in(app_data)
    response = app_data.client.patch(f"/orders/{order.id}/status", json={"status": "accepted"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert stored(app_data, order.id) == order


def test_with_a_bad_token_is_401(app_data):
    order = order_in(app_data)
    response = app_data.client.patch(
        f"/orders/{order.id}/status",
        json={"status": "accepted"},
        headers={"Authorization": "Bearer nope"},
    )
    assert response.status_code == 401
