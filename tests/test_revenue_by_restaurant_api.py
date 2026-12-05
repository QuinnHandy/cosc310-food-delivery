"""GET /reports/revenue-by-restaurant (#159) through HTTP, on temporary data.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4, Bob 5,
Carol 6 (deactivated), driver1 7, driver2 8. The committed orders.json has no orders.
"""

import pytest

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft

S = OrderStatus
URL = "/reports/revenue-by-restaurant"


def orders_file(app_data):
    return app_data.data_dir / "orders.json"


def add_order(app_data, status, restaurant_id=1, unit_price=10.0, quantity=1, name=None):
    repo = OrderRepository(orders_file(app_data))
    draft = make_draft(customer_id=4, unit_price=unit_price, quantity=quantity, restaurant_id=restaurant_id)
    if name:
        draft = draft.model_copy(update={"restaurant_name": name})
    order = repo.add(draft)
    if status != S.placed:
        repo.update_status(order.id, status, changed_by=1)
    return order


def report(app_data, who="admin"):
    return app_data.client.get(URL, headers=app_data.headers[who])


# ---- the rows ----


def test_a_row_has_restaurant_id_name_order_count_and_revenue(app_data):
    add_order(app_data, S.delivered, restaurant_id=1, unit_price=10.0, quantity=2, name="Golden Dragon")
    response = report(app_data)
    assert response.status_code == 200
    assert response.json() == [
        {"restaurant_id": 1, "restaurant_name": "Golden Dragon", "order_count": 1, "revenue": 20.0}
    ]


def test_only_delivered_orders_count(app_data):
    for status in S:
        add_order(app_data, status, restaurant_id=1, unit_price=10.0)
    [row] = report(app_data).json()
    assert (row["order_count"], row["revenue"]) == (1, 10.0)


def test_cancelled_and_in_progress_orders_alone_give_an_empty_list(app_data):
    for status in S:
        if status != S.delivered:
            add_order(app_data, status)
    response = report(app_data)
    assert response.status_code == 200
    assert response.json() == []


def test_revenue_leaves_out_the_delivery_fee(app_data):
    order = add_order(app_data, S.delivered, unit_price=10.0)
    assert order.total > order.subtotal
    assert report(app_data).json()[0]["revenue"] == order.subtotal


def test_sorted_by_revenue_descending_then_restaurant_id_ascending(app_data):
    add_order(app_data, S.delivered, restaurant_id=3, unit_price=10.0)
    add_order(app_data, S.delivered, restaurant_id=2, unit_price=10.0)
    add_order(app_data, S.delivered, restaurant_id=1, unit_price=5.0)
    add_order(app_data, S.delivered, restaurant_id=4, unit_price=40.0)
    assert [row["restaurant_id"] for row in report(app_data).json()] == [4, 2, 3, 1]


def test_the_name_comes_from_the_order_snapshot_not_the_restaurant_record(app_data):
    add_order(app_data, S.delivered, restaurant_id=1, name="Name At Checkout")
    renamed = app_data.client.patch(
        "/restaurants/1", json={"name": "Renamed Later"}, headers=app_data.headers["owner1"]
    )
    assert renamed.status_code == 200
    assert report(app_data).json()[0]["restaurant_name"] == "Name At Checkout"


def test_a_delivery_made_through_a_status_change_shows_up(app_data):
    add_order(app_data, S.placed)
    assert report(app_data).json() == []
    OrderRepository(orders_file(app_data)).update_status(1, S.delivered, changed_by=1)
    assert report(app_data).json()[0]["order_count"] == 1


def test_the_response_rows_have_only_the_four_fields(app_data):
    add_order(app_data, S.delivered)
    assert set(report(app_data).json()[0]) == {
        "restaurant_id",
        "restaurant_name",
        "order_count",
        "revenue",
    }


# ---- empty data ----


def test_no_orders_gives_200_and_an_empty_list(app_data):
    orders_file(app_data).write_text("[]", encoding="utf-8")
    response = report(app_data)
    assert response.status_code == 200
    assert response.json() == []


def test_a_missing_orders_file_also_gives_an_empty_list(app_data):
    orders_file(app_data).unlink(missing_ok=True)
    assert report(app_data).json() == []


def test_the_committed_seed_data_gives_an_empty_list(app_data):
    assert report(app_data).json() == []


# ---- nothing is written ----


def test_reading_the_report_changes_nothing_in_storage(app_data):
    add_order(app_data, S.delivered)
    add_order(app_data, S.placed, restaurant_id=2)
    before = orders_file(app_data).read_bytes()
    report(app_data)
    report(app_data)
    assert orders_file(app_data).read_bytes() == before


# ---- admin only ----


@pytest.mark.parametrize("who", ["owner1", "owner2", "customer", "customer2", "driver1", "deactivated"])
def test_only_an_admin_may_read_the_report(app_data, who):
    add_order(app_data, S.delivered)
    response = report(app_data, who)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert isinstance(response.json(), dict)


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
