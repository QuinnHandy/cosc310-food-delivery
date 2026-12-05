"""Order rules (#95, #96, #146, #149): who may see which orders and who may move an order to which
status. Does no file access of its own."""

from app.core.errors import ConflictError, ForbiddenError
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderNotFoundError, OrderRepository
from app.schemas.delivery import DeliveryStatus
from app.schemas.order import Order, OrderStatus
from app.schemas.user import User, UserRole
from app.services.customer_service import CustomerService
from app.services.restaurant_service import RestaurantService

# ---- Order status transitions (#146) ----
#
# The one place that says how an order may move between statuses. Every endpoint that changes
# a status (owner updates #147, cancelling #148, the delivery workflow #156/#157) goes through
# OrderService.change_status, which applies this table.
#
# Key:   (current status, requested status)
# Value: the roles allowed to make that change.
#
#   placed           -> accepted          restaurant_owner, admin
#   accepted         -> preparing         restaurant_owner, admin
#   preparing        -> ready_for_pickup  restaurant_owner, admin
#   ready_for_pickup -> out_for_delivery  driver, admin
#   out_for_delivery -> delivered         driver, admin
#   placed           -> cancelled         customer, restaurant_owner, admin
#   accepted         -> cancelled         customer, restaurant_owner, admin
#
# Any pair not listed is refused with a 409, including skipping a step, going backwards and
# leaving delivered or cancelled (both final). Roles are plain strings that match
# UserRole values. A driver may only make these changes on an order whose delivery is
# assigned to them (checked in _check_may_touch).
_OWNER_OR_ADMIN = frozenset({"restaurant_owner", "admin"})
_DRIVER_OR_ADMIN = frozenset({"driver", "admin"})
_CANCELLERS = frozenset({"customer", "restaurant_owner", "admin"})

STATUS_TRANSITIONS: dict[tuple[OrderStatus, OrderStatus], frozenset[str]] = {
    (OrderStatus.placed, OrderStatus.accepted): _OWNER_OR_ADMIN,
    (OrderStatus.accepted, OrderStatus.preparing): _OWNER_OR_ADMIN,
    (OrderStatus.preparing, OrderStatus.ready_for_pickup): _OWNER_OR_ADMIN,
    (OrderStatus.ready_for_pickup, OrderStatus.out_for_delivery): _DRIVER_OR_ADMIN,
    (OrderStatus.out_for_delivery, OrderStatus.delivered): _DRIVER_OR_ADMIN,
    (OrderStatus.placed, OrderStatus.cancelled): _CANCELLERS,
    (OrderStatus.accepted, OrderStatus.cancelled): _CANCELLERS,
}


class OrderNotAllowedError(ForbiddenError):
    """Raised when a customer asks for an order that belongs to someone else."""


class InvalidStatusTransitionError(ConflictError):
    """Raised when the transition table has no entry for the requested status change."""

    def __init__(self, order_id: int, current: OrderStatus, requested: OrderStatus) -> None:
        super().__init__(
            f"Cannot change order {order_id} from '{current.value}' to '{requested.value}'"
        )


class OrderStatusNotAllowedError(ForbiddenError):
    """Raised when the user may not make a status change that is otherwise valid."""


class OrderService:
    """Lists a customer's orders and changes order statuses through the order repository.

    A customer only ever sees their own orders: the ID always comes from the signed-in user,
    never from the request. An admin names the customer, and the customer must exist.
    Viewing one order (#95): a customer may only open their own order; an admin may open any;
    a restaurant owner may open any order placed at their own restaurant (#149).
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        customer_service: CustomerService,
        restaurant_service: RestaurantService,
        delivery_repository: DeliveryRepository | None = None,
    ) -> None:
        self._orders = order_repository
        self._customers = customer_service
        self._restaurants = restaurant_service
        # Needed only to check which orders a driver may touch. Without it, drivers may
        # touch no orders at all.
        self._deliveries = delivery_repository

    def list_my_orders(self, user: User) -> list[Order]:
        """The signed-in customer's orders, newest first. An empty list if they have none."""
        return self._orders.list_for_customer(user.id)

    def list_orders_for_customer(self, customer_id: int) -> list[Order]:
        """Any customer's orders, newest first (for admins).

        Raises CustomerNotFoundError if the ID is unknown or belongs to an owner or admin.
        An existing customer with no orders gives an empty list.
        """
        self._customers.get_customer(customer_id)
        return self._orders.list_for_customer(customer_id)

    def list_restaurant_orders(
        self, restaurant_id: int, status: OrderStatus | None = None
    ) -> list[Order]:
        """A restaurant's orders, newest first (#149), optionally only those with `status`.

        Raises RestaurantNotFoundError if no restaurant has this ID. A restaurant with no
        orders (or none with that status) gives an empty list. Who may ask is decided at the
        route by `require_restaurant_access`: an admin, or the owner of this restaurant.
        """
        self._restaurants.get_restaurant(restaurant_id)
        orders = self._orders.list_for_restaurant(restaurant_id)
        if status is None:
            return orders
        return [order for order in orders if order.status == status]

    def get_order(self, user: User, order_id: int) -> Order:
        """One order (#95, #149). A customer may view their own, an admin may view any, and a
        restaurant owner may view any order placed at their own restaurant.

        Raises OrderNotFoundError if no order has this ID, and OrderNotAllowedError if the
        order belongs to someone else (another customer, or another restaurant).
        """
        order = self._orders.get_by_id(order_id)
        if user.role == UserRole.admin:
            return order
        if user.role == UserRole.customer and order.customer_id == user.id:
            return order
        if user.role == UserRole.restaurant_owner and order.restaurant_id == user.restaurant_id:
            return order
        raise OrderNotAllowedError("You do not have permission to view this order")

    
    def validate_status_change(
        self, user: User, order_id: int, new_status: OrderStatus
    ) -> Order:
        """Validate an order transition without modifying stored data (#165).

        Checks that the order exists, the caller has permission,
        the transition is valid and the caller's role permits it.

        Workflows that intend to write must hold the order lock
        across validation and persistence.
        """
        order = self._orders.get_by_id(order_id)

        # Check ownership before exposing the order's current status.
        self._check_may_touch(user, order)

        # Use the shared transition table for every workflow.
        allowed_roles = STATUS_TRANSITIONS.get(
            (order.status, new_status)
        )

        if allowed_roles is None:
            raise InvalidStatusTransitionError(
                order_id, order.status, new_status
            )

        if user.role.value not in allowed_roles:
            raise OrderStatusNotAllowedError(
                f"A {user.role.value} cannot change an order "
                f"to '{new_status.value}'"
            )

        return order

    def change_status(
        self, user: User, order_id: int, new_status: OrderStatus
    ) -> Order:
        """Change an order's status, including cancellation (#165).

        Write order:
        1. Acquire the order repository lock.
        2. Validate existence, ownership, transition and role.
        3. Persist the new status and append its history entry.

        Validation failures leave storage untouched. If the order
        save fails, the error propagates and the previous order
        remains stored.

        Cancellation uses the same transition rules and does not
        modify delivery data because only placed or accepted
        orders may be cancelled.

        Only status and status_history are changed.
        """
        with self._orders.locked():
            self.validate_status_change(
                user, order_id, new_status
            )

            return self._orders.update_status(
                order_id, new_status, user.id
            )


    def _check_may_touch(self, user: User, order: Order) -> None:
        """Raises OrderStatusNotAllowedError (403) if the order is not this user's to change."""
        if user.role == UserRole.admin:
            return
        if user.role == UserRole.restaurant_owner and order.restaurant_id != user.restaurant_id:
            raise OrderStatusNotAllowedError("You can only change orders for your own restaurant")
        if user.role == UserRole.customer and order.customer_id != user.id:
            raise OrderStatusNotAllowedError("You can only change your own orders")
        if user.role == UserRole.driver and not self._is_drivers_order(user, order):
            raise OrderStatusNotAllowedError(
                "You can only change orders on a delivery assigned to you"
            )

    def _is_drivers_order(self, user: User, order: Order) -> bool:
        """True if a delivery for this order that is not cancelled is assigned to this driver.

        A delivered delivery still counts, because DeliveryService saves the delivery before
        it moves the order (#156, #157).
        """
        if self._deliveries is None:
            return False
        return any(
            delivery.order_id == order.id and delivery.status != DeliveryStatus.cancelled
            for delivery in self._deliveries.list_by_driver(user.id)
        )
