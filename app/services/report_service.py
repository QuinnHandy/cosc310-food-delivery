"""Admin reports (#161). Read-only: it counts what the repositories hold and never changes it.
Does no file access of its own."""

from app.repositories.order_repository import OrderRepository
from app.schemas.order import OrderStatus
from app.schemas.report import OrderStatusCounts


class ReportService:
    def __init__(self, orders: OrderRepository) -> None:
        self._orders = orders

    def order_status_counts(self) -> OrderStatusCounts:
        """Counts the stored orders by status (#161).

        Every OrderStatus is in the result, with 0 when no order has it, so a new status added
        to the enum shows up here without a code change. With no orders at all, every count is
        0 and the total is 0. Cancelled and delivered orders are counted like any other.
        """
        counts = {status: 0 for status in OrderStatus}
        for order in self._orders.list_all():
            counts[order.status] += 1
        return OrderStatusCounts(counts=counts, total=sum(counts.values()))
