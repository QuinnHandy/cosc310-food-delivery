"""Admin reports (#161, #159). Read-only: it counts what the repositories hold and never changes it.
Does no file access of its own."""

from decimal import Decimal

from app.repositories.order_repository import OrderRepository
from app.schemas.order import Order, OrderStatus
from app.schemas.report import OrderStatusCounts, RestaurantRevenue
from app.services.pricing import to_money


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

    def revenue_by_restaurant(self) -> list[RestaurantRevenue]:
        """Revenue and order count per restaurant, from delivered orders only (#159).

        Only `delivered` orders count; cancelled and in-progress orders do not. Revenue is the sum
        of each order's `subtotal` (the food), not the `total`, because the delivery fee is not the
        restaurant's money. Amounts are added as Decimal and rounded to cents. A restaurant is
        identified by the restaurant ID on its orders, and its name is the one saved on its most
        recent (highest ID) delivered order, so deleted or renamed restaurants still read correctly.

        Sorted by revenue, highest first; restaurants with the same revenue are ordered by
        restaurant ID, lowest first. With no delivered orders the result is an empty list.
        """
        by_restaurant: dict[int, list[Order]] = {}
        for order in self._orders.list_all():
            if order.status == OrderStatus.delivered:
                by_restaurant.setdefault(order.restaurant_id, []).append(order)

        rows: list[tuple[Decimal, RestaurantRevenue]] = []
        for restaurant_id, orders in by_restaurant.items():
            revenue = to_money(sum((to_money(order.subtotal) for order in orders), Decimal("0")))
            latest = max(orders, key=lambda order: order.id)
            rows.append(
                (
                    revenue,
                    RestaurantRevenue(
                        restaurant_id=restaurant_id,
                        restaurant_name=latest.restaurant_name,
                        order_count=len(orders),
                        revenue=float(revenue),
                    ),
                )
            )
        rows.sort(key=lambda row: (-row[0], row[1].restaurant_id))
        return [row for _, row in rows]
