from datetime import datetime, timezone
from pathlib import Path

from app.core.errors import NotFoundError
from app.repositories.json_store import JsonStore, next_id
from app.schemas.order import Order, OrderDraft, OrderStatus, StatusChange


class OrderNotFoundError(NotFoundError):
    """Raised when an order ID does not exist."""


class OrderRepository:
    """Reads and writes orders in a JSON file. A missing file means there are no orders yet.

    Only stores orders; the rules about who may place, see or move one live in the service.
    Orders are never deleted. The only edit is a status change (update_status), which never
    touches the snapshot (items, prices, totals, address).
    """

    def __init__(self, order_file: Path) -> None:
        self._store = JsonStore(order_file, Order, "order", missing_ok=True)

    def list_all(self) -> list[Order]:
        orders = self._store.load()
        self._store.require_unique_ids(orders)
        return orders

    def get_by_id(self, order_id: int) -> Order:
        for order in self.list_all():
            if order.id == order_id:
                return order
        raise OrderNotFoundError(f"Order {order_id} not found")

    def list_for_customer(self, customer_id: int) -> list[Order]:
        """The customer's orders, newest first. Empty if they have none."""
        mine = [order for order in self.list_all() if order.customer_id == customer_id]
        return sorted(mine, key=lambda order: order.id, reverse=True)

    def list_for_restaurant(self, restaurant_id: int) -> list[Order]:
        """The restaurant's orders, newest first. Empty if it has none."""
        theirs = [order for order in self.list_all() if order.restaurant_id == restaurant_id]
        return sorted(theirs, key=lambda order: order.id, reverse=True)

    def add(self, draft: OrderDraft) -> Order:
        """Saves a new order with the next unused ID and the current time, and returns it.

        Its status history starts with one 'placed' entry made by the customer.
        """
        with self._store.locked():
            orders = self.list_all()
            created_at = datetime.now(timezone.utc)
            order = Order(
                **draft.model_dump(),
                id=next_id(orders),
                created_at=created_at,
                status_history=[
                    StatusChange(
                        status=OrderStatus.placed, changed_at=created_at, changed_by=draft.customer_id
                    )
                ],
            )
            self._store.save([*orders, order])
        return order

    def locked(self):
        """Holds the order file's lock across several calls (#166).

        OrderService.change_status uses this so that its read, its checks and its write are
        one step that no other request can interleave with.
        """
        return self._store.locked()

    def update_status(self, order_id: int, new_status: OrderStatus, changed_by: int) -> Order:
        """Sets the order's status, appends the change to its history, saves and returns it.

        Does not check whether the change is allowed; OrderService does that.
        Raises OrderNotFoundError if no order has this ID.
        """
        with self._store.locked():
            orders = self.list_all()
            for index, order in enumerate(orders):
                if order.id == order_id:
                    change = StatusChange(
                        status=new_status, changed_at=datetime.now(timezone.utc), changed_by=changed_by
                    )
                    updated = order.model_copy(
                        update={
                            "status": new_status,
                            "status_history": [*order.status_history, change],
                        }
                    )
                    orders[index] = updated
                    self._store.save(orders)
                    return updated
        raise OrderNotFoundError(f"Order {order_id} not found")
