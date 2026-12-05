"""ReportService.order_status_counts (#161), on temporary data."""

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app.services.report_service import ReportService
from test_order_service import make_draft

S = OrderStatus


def service_with(tmp_path, *statuses: OrderStatus) -> ReportService:
    repo = OrderRepository(tmp_path / "orders.json")
    for status in statuses:
        order = repo.add(make_draft())
        if status != S.placed:
            repo.update_status(order.id, status, changed_by=1)
    return ReportService(repo)


def test_no_orders_gives_zero_for_every_status(tmp_path):
    result = service_with(tmp_path).order_status_counts()
    assert result.counts == {status: 0 for status in S}
    assert result.total == 0


def test_counts_each_status_and_the_total(tmp_path):
    result = service_with(tmp_path, S.placed, S.placed, S.delivered, S.cancelled).order_status_counts()
    assert result.counts[S.placed] == 2
    assert result.counts[S.delivered] == 1
    assert result.counts[S.cancelled] == 1
    assert result.counts[S.accepted] == 0
    assert result.total == 4


def test_every_status_in_the_enum_is_a_key(tmp_path):
    result = service_with(tmp_path, S.accepted).order_status_counts()
    assert list(result.counts) == list(S)


def test_the_report_does_not_change_the_orders(tmp_path):
    service = service_with(tmp_path, S.placed, S.accepted)
    before = (tmp_path / "orders.json").read_bytes()
    service.order_status_counts()
    assert (tmp_path / "orders.json").read_bytes() == before


# ---- ReportService.revenue_by_restaurant (#159) ----


from test_order_service import make_draft as _draft  # noqa: E402


def revenue_service(tmp_path, *orders) -> ReportService:
    """Saves (status, restaurant_id, unit_price, quantity[, name]) orders and returns the service."""
    repo = OrderRepository(tmp_path / "orders.json")
    for status, restaurant_id, unit_price, quantity, *name in orders:
        draft = _draft(unit_price=unit_price, quantity=quantity, restaurant_id=restaurant_id)
        if name:
            draft = draft.model_copy(update={"restaurant_name": name[0]})
        order = repo.add(draft)
        if status != S.placed:
            repo.update_status(order.id, status, changed_by=1)
    return ReportService(repo)


def test_no_orders_gives_an_empty_revenue_list(tmp_path):
    assert revenue_service(tmp_path).revenue_by_restaurant() == []


def test_only_delivered_orders_count(tmp_path):
    service = revenue_service(
        tmp_path,
        (S.delivered, 1, 10.0, 1),
        (S.cancelled, 1, 10.0, 1),
        (S.placed, 1, 10.0, 1),
        (S.accepted, 1, 10.0, 1),
        (S.preparing, 1, 10.0, 1),
        (S.ready_for_pickup, 1, 10.0, 1),
        (S.out_for_delivery, 1, 10.0, 1),
    )
    [row] = service.revenue_by_restaurant()
    assert (row.order_count, row.revenue) == (1, 10.0)


def test_a_restaurant_with_no_delivered_order_is_left_out(tmp_path):
    service = revenue_service(tmp_path, (S.delivered, 1, 10.0, 1), (S.cancelled, 2, 99.0, 1))
    assert [row.restaurant_id for row in service.revenue_by_restaurant()] == [1]


def test_orders_are_grouped_by_restaurant_with_count_and_revenue(tmp_path):
    service = revenue_service(
        tmp_path,
        (S.delivered, 1, 10.0, 2),  # 20.00
        (S.delivered, 1, 5.0, 1),  # 5.00
        (S.delivered, 2, 7.5, 2),  # 15.00
    )
    rows = {row.restaurant_id: row for row in service.revenue_by_restaurant()}
    assert (rows[1].order_count, rows[1].revenue) == (2, 25.0)
    assert (rows[2].order_count, rows[2].revenue) == (1, 15.0)


def test_revenue_is_the_subtotal_without_the_delivery_fee(tmp_path):
    [row] = revenue_service(tmp_path, (S.delivered, 1, 10.0, 1)).revenue_by_restaurant()
    assert row.revenue == 10.0  # the order total is 14.99


def test_sorted_by_revenue_descending(tmp_path):
    service = revenue_service(
        tmp_path, (S.delivered, 1, 5.0, 1), (S.delivered, 2, 50.0, 1), (S.delivered, 3, 20.0, 1)
    )
    assert [row.restaurant_id for row in service.revenue_by_restaurant()] == [2, 3, 1]


def test_ties_are_broken_by_restaurant_id_ascending(tmp_path):
    service = revenue_service(
        tmp_path, (S.delivered, 3, 10.0, 1), (S.delivered, 1, 10.0, 1), (S.delivered, 2, 10.0, 1)
    )
    assert [row.restaurant_id for row in service.revenue_by_restaurant()] == [1, 2, 3]


def test_the_name_is_the_snapshot_on_the_most_recent_delivered_order(tmp_path):
    service = revenue_service(
        tmp_path,
        (S.delivered, 1, 10.0, 1, "Old Name"),
        (S.delivered, 1, 10.0, 1, "New Name"),
        (S.cancelled, 1, 10.0, 1, "Cancelled Name"),
    )
    [row] = service.revenue_by_restaurant()
    assert row.restaurant_name == "New Name"


def test_cents_add_up_exactly(tmp_path):
    service = revenue_service(tmp_path, *[(S.delivered, 1, 0.1, 1)] * 3)
    [row] = service.revenue_by_restaurant()
    assert row.revenue == 0.3


def test_the_revenue_report_does_not_change_the_orders(tmp_path):
    service = revenue_service(tmp_path, (S.delivered, 1, 10.0, 1), (S.placed, 2, 5.0, 1))
    before = (tmp_path / "orders.json").read_bytes()
    service.revenue_by_restaurant()
    assert (tmp_path / "orders.json").read_bytes() == before


# ---- ReportService.top_items (#160) ----

from app.schemas.order import OrderLine  # noqa: E402


def top_items_service(tmp_path, *orders) -> ReportService:
    """Saves (status, restaurant_id, restaurant_name, [(item_id, name, quantity), ...]) orders."""
    repo = OrderRepository(tmp_path / "orders.json")
    for status, restaurant_id, restaurant_name, lines in orders:
        draft = _draft(restaurant_id=restaurant_id).model_copy(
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
    return ReportService(repo)


def test_no_orders_gives_an_empty_top_items_list(tmp_path):
    assert top_items_service(tmp_path).top_items() == []


def test_quantities_are_added_up_per_item_across_orders(tmp_path):
    service = top_items_service(
        tmp_path,
        (S.delivered, 1, "Golden Dragon", [(1, "Kung Pao", 2), (2, "Rolls", 1)]),
        (S.placed, 1, "Golden Dragon", [(1, "Kung Pao", 3)]),
    )
    rows = {row.menu_item_id: row.total_quantity for row in service.top_items()}
    assert rows == {1: 5, 2: 1}


def test_cancelled_orders_do_not_count_but_in_progress_ones_do(tmp_path):
    service = top_items_service(
        tmp_path,
        (S.cancelled, 1, "Golden Dragon", [(1, "Kung Pao", 50)]),
        (S.preparing, 1, "Golden Dragon", [(1, "Kung Pao", 2)]),
        (S.delivered, 1, "Golden Dragon", [(1, "Kung Pao", 1)]),
    )
    [row] = service.top_items()
    assert row.total_quantity == 3


def test_an_item_only_in_cancelled_orders_is_left_out(tmp_path):
    service = top_items_service(tmp_path, (S.cancelled, 1, "Golden Dragon", [(1, "Kung Pao", 4)]))
    assert service.top_items() == []


def test_sorted_by_quantity_descending_then_item_id_ascending(tmp_path):
    service = top_items_service(
        tmp_path,
        (S.delivered, 1, "A", [(3, "C", 2), (1, "A", 2), (2, "B", 5), (4, "D", 1)]),
    )
    assert [row.menu_item_id for row in service.top_items()] == [2, 1, 3, 4]


def test_limit_keeps_only_the_first_rows_of_the_ranking(tmp_path):
    service = top_items_service(
        tmp_path, (S.delivered, 1, "A", [(1, "A", 1), (2, "B", 3), (3, "C", 2)])
    )
    assert [row.menu_item_id for row in service.top_items(limit=2)] == [2, 3]


def test_the_default_limit_is_ten(tmp_path):
    lines = [(i, f"Item {i}", 1) for i in range(1, 13)]
    service = top_items_service(tmp_path, (S.delivered, 1, "A", lines))
    assert len(service.top_items()) == 10


def test_name_and_restaurant_come_from_the_most_recent_non_cancelled_order(tmp_path):
    service = top_items_service(
        tmp_path,
        (S.delivered, 1, "Old Place", [(1, "Old Name", 1)]),
        (S.delivered, 1, "New Place", [(1, "New Name", 1)]),
        (S.cancelled, 1, "Cancelled Place", [(1, "Cancelled Name", 1)]),
    )
    [row] = service.top_items()
    assert (row.name, row.restaurant_name, row.restaurant_id) == ("New Name", "New Place", 1)
    assert row.total_quantity == 2


def test_the_top_items_report_does_not_change_the_orders(tmp_path):
    service = top_items_service(tmp_path, (S.delivered, 1, "A", [(1, "A", 1)]))
    before = (tmp_path / "orders.json").read_bytes()
    service.top_items()
    assert (tmp_path / "orders.json").read_bytes() == before
