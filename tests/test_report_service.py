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
