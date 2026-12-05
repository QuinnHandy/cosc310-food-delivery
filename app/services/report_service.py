"""Admin reports (#161, #159, #160). Read-only: it counts what the repositories hold and never changes it.
Does no file access of its own."""

from decimal import Decimal

from app.repositories.order_repository import OrderRepository
from app.schemas.order import Order, OrderStatus
from app.schemas.report import OrderStatusCounts, RestaurantRevenue, TopItem
from app.services.pricing import to_money

TOP_ITEMS_DEFAULT_LIMIT = 10
TOP_ITEMS_MAX_LIMIT = 100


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

    def top_items(self, limit: int = TOP_ITEMS_DEFAULT_LIMIT) -> list[TopItem]:
        """The most-ordered menu items, by total quantity, from non-cancelled orders (#160).

        Every order that is not `cancelled` counts, including ones still in progress. Quantities
        are added up per menu item ID. The name and restaurant are the snapshot on the most
        recent (highest ID) non-cancelled order that has the item, so renamed or deactivated items
        still appear with the name they were ordered under.

        Sorted by total quantity, highest first; items with the same quantity are ordered by menu
        item ID, lowest first. At most `limit` items are returned. With no orders the result is an
        empty list.
        """
        totals: dict[int, int] = {}
        latest: dict[int, tuple[int, str, int, str]] = {}  # item -> (order id, name, rest id, rest name)
        for order in self._orders.list_all():
            if order.status == OrderStatus.cancelled:
                continue
            for line in order.items:
                totals[line.menu_item_id] = totals.get(line.menu_item_id, 0) + line.quantity
                seen = latest.get(line.menu_item_id)
                if seen is None or order.id > seen[0]:
                    latest[line.menu_item_id] = (order.id, line.name, order.restaurant_id, order.restaurant_name)

        ranked = sorted(totals, key=lambda item_id: (-totals[item_id], item_id))
        return [
            TopItem(
                menu_item_id=item_id,
                name=latest[item_id][1],
                restaurant_id=latest[item_id][2],
                restaurant_name=latest[item_id][3],
                total_quantity=totals[item_id],
            )
            for item_id in ranked[:limit]
        ]
