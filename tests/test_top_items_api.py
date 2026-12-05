"""GET /reports/top-items?limit=N (#160) through HTTP, on temporary data.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4, Bob 5,
Carol 6 (deactivated), driver1 7, driver2 8. The committed orders.json has no orders.
"""

import pytest

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderLine, OrderStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_order_service import make_draft

S = OrderStatus
URL = "/reports/top-items"


def orders_file(app_data):
    return app_data.data_dir / "orders.json"


def add_order(app_data, status, lines, restaurant_id=1, restaurant_name="Golden Dragon"):
    """Saves an order of (menu_item_id, name, quantity) lines, moved straight to the status."""
    repo = OrderRepository(orders_file(app_data))
    draft = make_draft(customer_id=4, restaurant_id=restaurant_id).model_copy(
        update={
            "restaurant_name": restaurant_name,
            "items": [
                OrderLine(menu_item_id=i, name=n, unit_price=10.0, quantity=q, line_total=10.0 * q)
                for i, n, q in lines
            ],
        }
    )
    order = repo.add(draft)
    if status != S.placed:
        repo.update_status(order.id, status, changed_by=1)
    return order


def report(app_data, who="admin", **params):
    return app_data.client.get(URL, params=params, headers=app_data.headers[who])


# ---- the rows ----


def test_a_row_has_item_id_name_restaurant_and_total_quantity(app_data):
    add_order(app_data, S.delivered, [(1, "Kung Pao Chicken", 3)])
    response = report(app_data)
    assert response.status_code == 200
    assert response.json() == [
        {
            "menu_item_id": 1,
            "name": "Kung Pao Chicken",
            "restaurant_id": 1,
            "restaurant_name": "Golden Dragon",
            "total_quantity": 3,
        }
    ]


def test_cancelled_orders_are_not_counted_and_in_progress_ones_are(app_data):
    add_order(app_data, S.cancelled, [(1, "Kung Pao", 10)])
    add_order(app_data, S.placed, [(1, "Kung Pao", 1)])
    add_order(app_data, S.delivered, [(1, "Kung Pao", 2)])
    assert report(app_data).json()[0]["total_quantity"] == 3


def test_sorted_by_quantity_descending_then_item_id_ascending(app_data):
    add_order(app_data, S.delivered, [(3, "C", 2), (1, "A", 2), (2, "B", 5), (4, "D", 1)])
    assert [row["menu_item_id"] for row in report(app_data).json()] == [2, 1, 3, 4]


def test_a_renamed_or_deactivated_item_still_appears_with_its_snapshot_name(app_data):
    add_order(app_data, S.delivered, [(1, "Name At Checkout", 2)])
    owner = app_data.headers["owner1"]
    renamed = app_data.client.patch(
        "/restaurants/1/menu/items/1", json={"name": "Renamed Later"}, headers=owner
    )
    assert renamed.status_code == 200
    gone = app_data.client.delete("/restaurants/1/menu/items/1", headers=owner)
    assert gone.status_code == 204
    [row] = report(app_data).json()
    assert row["name"] == "Name At Checkout"


def test_the_restaurant_comes_from_the_order_snapshot(app_data):
    add_order(app_data, S.delivered, [(7, "Pho", 1)], restaurant_id=2, restaurant_name="Pho Saigon")
    row = report(app_data).json()[0]
    assert (row["restaurant_id"], row["restaurant_name"]) == (2, "Pho Saigon")


# ---- limit ----


def test_limit_defaults_to_ten(app_data):
    add_order(app_data, S.delivered, [(i, f"Item {i}", 1) for i in range(1, 13)])
    assert len(report(app_data).json()) == 10


def test_limit_returns_only_that_many_rows(app_data):
    add_order(app_data, S.delivered, [(1, "A", 1), (2, "B", 3), (3, "C", 2)])
    assert [row["menu_item_id"] for row in report(app_data, limit=2).json()] == [2, 3]


def test_a_limit_bigger_than_the_data_returns_everything(app_data):
    add_order(app_data, S.delivered, [(1, "A", 1), (2, "B", 3)])
    assert len(report(app_data, limit=100).json()) == 2


@pytest.mark.parametrize("limit", ["0", "-1", "101", "abc", "2.5", ""])
def test_a_bad_limit_is_422(app_data, limit):
    add_order(app_data, S.delivered, [(1, "A", 1)])
    assert report(app_data, limit=limit).status_code == 422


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


def test_only_cancelled_orders_give_an_empty_list(app_data):
    add_order(app_data, S.cancelled, [(1, "A", 4)])
    assert report(app_data).json() == []


# ---- nothing is written ----


def test_reading_the_report_changes_nothing_in_storage(app_data):
    add_order(app_data, S.delivered, [(1, "A", 1)])
    add_order(app_data, S.placed, [(2, "B", 1)])
    before = orders_file(app_data).read_bytes()
    report(app_data)
    report(app_data, limit=1)
    assert orders_file(app_data).read_bytes() == before


# ---- admin only ----


@pytest.mark.parametrize("who", ["owner1", "owner2", "customer", "customer2", "driver1", "deactivated"])
def test_only_an_admin_may_read_the_report(app_data, who):
    add_order(app_data, S.delivered, [(1, "A", 1)])
    response = report(app_data, who)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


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
