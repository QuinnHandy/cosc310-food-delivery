"""GET /reports/order-status-counts (#161) through HTTP, on temporary data.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4, Bob 5,
Carol 6 (deactivated), driver1 7, driver2 8. The committed orders.json has no orders.
"""

import json

import pytest

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft

S = OrderStatus
URL = "/reports/order-status-counts"
ALL_ZERO = {status.value: 0 for status in S}


def orders_file(app_data):
    return app_data.data_dir / "orders.json"


def add_orders(app_data, *statuses: OrderStatus) -> None:
    """Saves one new order per status, moved straight to it (the rules are tested elsewhere)."""
    repo = OrderRepository(orders_file(app_data))
    for status in statuses:
        order = repo.add(make_draft(customer_id=4))
        if status != S.placed:
            repo.update_status(order.id, status, changed_by=1)


def report(app_data, who="admin"):
    return app_data.client.get(URL, headers=app_data.headers[who])


# ---- every status is listed, including those with 0 ----


def test_no_orders_gives_every_status_with_zero(app_data):
    orders_file(app_data).write_text("[]", encoding="utf-8")
    response = report(app_data)
    assert response.status_code == 200
    assert response.json() == {"counts": ALL_ZERO, "total": 0}


def test_a_missing_orders_file_also_gives_zero_for_every_status(app_data):
    orders_file(app_data).unlink(missing_ok=True)
    assert report(app_data).json() == {"counts": ALL_ZERO, "total": 0}


def test_the_committed_seed_data_gives_zero_for_every_status(app_data):
    assert report(app_data).json() == {"counts": ALL_ZERO, "total": 0}


def test_every_status_is_listed_in_the_order_an_order_moves_through_them(app_data):
    add_orders(app_data, S.delivered)
    assert list(report(app_data).json()["counts"]) == [status.value for status in S]


def test_a_status_nobody_has_is_still_listed_as_zero(app_data):
    add_orders(app_data, S.placed, S.placed)
    counts = report(app_data).json()["counts"]
    assert counts["placed"] == 2
    assert {name: n for name, n in counts.items() if name != "placed"} == {
        name: 0 for name in ALL_ZERO if name != "placed"
    }


# ---- the counts and the total match orders.json ----


def test_each_status_is_counted(app_data):
    add_orders(
        app_data,
        S.placed, S.placed,
        S.accepted,
        S.preparing,
        S.ready_for_pickup,
        S.out_for_delivery,
        S.delivered, S.delivered, S.delivered,
        S.cancelled,
    )
    assert report(app_data).json() == {
        "counts": {
            "placed": 2,
            "accepted": 1,
            "preparing": 1,
            "ready_for_pickup": 1,
            "out_for_delivery": 1,
            "delivered": 3,
            "cancelled": 1,
        },
        "total": 10,
    }


def test_the_total_matches_the_number_of_orders_in_orders_json(app_data):
    add_orders(app_data, S.placed, S.accepted, S.delivered, S.cancelled, S.cancelled)
    body = report(app_data).json()
    assert body["total"] == len(json.loads(orders_file(app_data).read_text(encoding="utf-8")))
    assert body["total"] == sum(body["counts"].values()) == 5


def test_orders_of_every_customer_and_restaurant_are_counted(app_data):
    repo = OrderRepository(orders_file(app_data))
    repo.add(make_draft(customer_id=4, restaurant_id=1))
    repo.add(make_draft(customer_id=5, restaurant_id=2))
    body = report(app_data).json()
    assert body["counts"]["placed"] == 2 and body["total"] == 2


def test_the_report_follows_a_status_change_made_through_the_api(app_data):
    add_orders(app_data, S.placed)
    moved = app_data.client.patch(
        "/orders/1/status", json={"status": "accepted"}, headers=app_data.headers["owner1"]
    )
    assert moved.status_code == 200
    counts = report(app_data).json()["counts"]
    assert (counts["placed"], counts["accepted"]) == (0, 1)


def test_a_cancelled_order_is_counted_as_cancelled(app_data):
    add_orders(app_data, S.placed)
    cancelled = app_data.client.post("/orders/1/cancel", headers=app_data.headers["customer"])
    assert cancelled.status_code == 200
    body = report(app_data).json()
    assert body["counts"]["cancelled"] == 1 and body["counts"]["placed"] == 0
    assert body["total"] == 1


def test_the_response_has_only_counts_and_total(app_data):
    assert set(report(app_data).json()) == {"counts", "total"}


def test_reading_the_report_changes_nothing_in_storage(app_data):
    add_orders(app_data, S.placed, S.accepted, S.delivered)
    before = orders_file(app_data).read_bytes()
    report(app_data)
    report(app_data)
    assert orders_file(app_data).read_bytes() == before


# ---- admin only ----


@pytest.mark.parametrize("who", ["owner1", "owner2", "customer", "customer2", "driver1", "deactivated"])
def test_only_an_admin_may_read_the_report(app_data, who):
    add_orders(app_data, S.placed)
    response = report(app_data, who)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert "counts" not in response.json()


def test_without_a_token_is_401(app_data):
    response = app_data.client.get(URL)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_with_a_bad_token_is_401(app_data):
    response = app_data.client.get(URL, headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


# ---- storage errors ----


def test_unreadable_order_data_is_a_clean_500(app_data):
    orders_file(app_data).write_text("this is not json", encoding="utf-8")
    response = report(app_data)
    assert response.status_code == 500
    assert response.json()["code"] == "data_access_error"
