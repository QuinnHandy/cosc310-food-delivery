"""Delivery rules (#153-#157): creating a delivery for a ready order, assigning a driver,
who may see a delivery, and moving it through pickup and drop-off.

Every order status change goes through OrderService.change_status, so the order transition
table in order_service.py stays the one place that says how an order may move.
Does no file access of its own.
"""

from app.core.errors import BusinessRuleError, ConflictError, ForbiddenError
from app.repositories.delivery_repository import (
    DeliveryNotFoundError,
    DeliveryRepository,
)
from app.repositories.order_repository import OrderRepository
from app.repositories.user_repository import UserNotFoundError, UserRepository
from app.schemas.delivery import Delivery, DeliveryStatus
from app.schemas.order import Order, OrderStatus
from app.schemas.user import User, UserRole
from app.services.order_service import OrderService
from app.services.validation import (
    can_manage_restaurant,
    can_view_order,
    require_active_account,
)

# ---- Delivery status transitions (#156, #157) ----
#
# Key:   (current delivery status, requested delivery status)
# Value: the order status the order moves to in the same operation.
#
#   assigned  -> picked_up  (order: ready_for_pickup -> out_for_delivery)
#   picked_up -> delivered  (order: out_for_delivery -> delivered)
#
# Assigning a driver (created/assigned -> assigned) has its own endpoint and does not change
# the order. Any other pair is refused with a 409, including skipping a step
# (created -> delivered) and anything out of delivered or cancelled.
DELIVERY_TRANSITIONS: dict[tuple[DeliveryStatus, DeliveryStatus], OrderStatus] = {
    (DeliveryStatus.assigned, DeliveryStatus.picked_up): OrderStatus.out_for_delivery,
    (DeliveryStatus.picked_up, DeliveryStatus.delivered): OrderStatus.delivered,
}

# A driver can be (re)assigned only before the food has left the restaurant.
ASSIGNABLE_STATUSES = frozenset({DeliveryStatus.created, DeliveryStatus.assigned})


class DeliveryNotAllowedError(ForbiddenError):
    """Raised when the user may not see or change this delivery."""


class OrderNotReadyError(ConflictError):
    """Raised when a delivery is requested for an order that is not ready_for_pickup."""


class DeliveryNotAssignableError(ConflictError):
    """Raised when a driver is assigned to a delivery that has already left or ended."""


class InvalidDeliveryTransitionError(ConflictError):
    """Raised when DELIVERY_TRANSITIONS has no entry for the requested change."""

    def __init__(self, delivery_id: int, current: DeliveryStatus, requested: DeliveryStatus) -> None:
        super().__init__(
            f"Cannot change delivery {delivery_id} from '{current.value}' to '{requested.value}'"
        )


class NotADriverError(BusinessRuleError):
    """Raised when the user to assign does not exist, is not a driver, or is deactivated."""


class NoDeliveryAddressError(BusinessRuleError):
    """Raised when the order snapshot has no delivery address to copy."""


class NoDeliveryForOrderError(DeliveryNotFoundError):
    """Raised when an order has never had a delivery."""


class DeliveryService:
    """Creates, assigns, shows and progresses deliveries.

    Checks always run in this order, so a 409 never shows the state of a delivery or order
    the caller may not touch: (1) the record exists (404), (2) the caller may act on it (403),
    (3) the change is allowed from the current status (409), (4) the request makes sense (422).
    """

    def __init__(
        self,
        delivery_repository: DeliveryRepository,
        order_repository: OrderRepository,
        order_service: OrderService,
        user_repository: UserRepository,
    ) -> None:
        self._deliveries = delivery_repository
        self._orders = order_repository
        self._order_service = order_service
        self._users = user_repository

    # ---- #153: create ----

    def create_for_order(self, user: User, order_id: int) -> Delivery:
        """Creates an unassigned delivery for a ready_for_pickup order.

        Only an admin or the owner of the order's restaurant may do it. The address is copied
        from the order snapshot, never from the customer's current profile.
        Raises OrderNotFoundError (404), DeliveryNotAllowedError (403), OrderNotReadyError or
        ActiveDeliveryExistsError (409), NoDeliveryAddressError (422).
        """
        with self._deliveries.locked():
            order = self._orders.get_by_id(order_id)
            self._check_owner_or_admin(user, order)

            if order.status != OrderStatus.ready_for_pickup:
                raise OrderNotReadyError(
                    f"Order {order_id} is '{order.status.value}', not 'ready_for_pickup'"
                )

            address = order.delivery_address.strip()
            if not address:
                raise NoDeliveryAddressError(f"Order {order_id} has no delivery address")

            # Raises ActiveDeliveryExistsError (409) if the order already has one.
            return self._deliveries.add(order_id, address)

    # ---- #154: assign ----

    def assign_driver(self, user: User, delivery_id: int, driver_id: int) -> Delivery:
        """Assigns (or reassigns) an active driver and sets the status to `assigned`.

        Only an admin or the owner of the order's restaurant may do it, and only while the
        delivery is created or assigned. Raises DeliveryNotFoundError (404),
        DeliveryNotAllowedError (403), DeliveryNotAssignableError (409), NotADriverError (422).
        """
        with self._deliveries.locked():
            delivery = self._deliveries.get_by_id(delivery_id)
            order = self._orders.get_by_id(delivery.order_id)
            self._check_owner_or_admin(user, order)

            if delivery.status not in ASSIGNABLE_STATUSES:
                raise DeliveryNotAssignableError(
                    f"Delivery {delivery_id} is '{delivery.status.value}' and can no longer "
                    "be assigned"
                )

            self._require_active_driver(driver_id)

            return self._deliveries.update(
                delivery.model_copy(
                    update={"driver_id": driver_id, "status": DeliveryStatus.assigned}
                )
            )

    # ---- #155: view ----

    def get_delivery(self, user: User, delivery_id: int) -> Delivery:
        """One delivery. Raises DeliveryNotFoundError (404) or DeliveryNotAllowedError (403)."""
        delivery = self._deliveries.get_by_id(delivery_id)
        order = self._orders.get_by_id(delivery.order_id)
        self._check_may_view(user, order, delivery)
        return delivery

    def get_for_order(self, user: User, order_id: int) -> Delivery:
        """The order's newest delivery (the active one, or the last finished one).

        Raises OrderNotFoundError (404), DeliveryNotAllowedError (403), and
        NoDeliveryForOrderError (404) if the order has never had a delivery.
        """
        order = self._orders.get_by_id(order_id)
        deliveries = self._deliveries.list_for_order(order_id)
        newest = deliveries[0] if deliveries else None
        self._check_may_view(user, order, newest)
        if newest is None:
            raise NoDeliveryForOrderError(f"Order {order_id} has no delivery")
        return newest

    def list_mine(self, user: User) -> list[Delivery]:
        """The signed-in driver's deliveries, newest first. Empty if they have none."""
        return self._deliveries.list_by_driver(user.id)

    # ---- #156, #157: progress ----

    
    def update_status(
        self,
        user: User,
        delivery_id: int,
        new_status: DeliveryStatus,
    ) -> Delivery:
        """Coordinate delivery pickup and completion (#165).

        Write order:
        1. Acquire the order and delivery repository locks.
        2. Validate delivery permissions and its status transition.
        3. Validate the associated order transition.
        4. Save the new delivery status.
        5. Save the corresponding order status and history.

        Validation failures occur before either record is written.

        If saving the delivery fails, the order is not modified.
        If saving the order fails, restore the previous delivery
        state and propagate the error.

        Compensation is best-effort: if the restoration itself
        fails, manual recovery may be required. JSON files do
        not provide a shared database transaction.
        """

        # Keep both workflows locked throughout validation and writes.
        # Acquire the order lock before the delivery lock.
        with self._orders.locked(), self._deliveries.locked():
            delivery = self._deliveries.get_by_id(delivery_id)

            # Only administrators and assigned drivers may progress
            # a delivery.
            is_admin = user.role == UserRole.admin

            is_assigned_driver = (
                user.role == UserRole.driver
                and delivery.driver_id == user.id
            )

            if not (is_admin or is_assigned_driver):
                raise DeliveryNotAllowedError(
                    "Only the assigned driver or an admin "
                    "can update this delivery"
                )

            # Determine the associated order transition.
            order_status = DELIVERY_TRANSITIONS.get(
                (delivery.status, new_status)
            )

            if order_status is None:
                raise InvalidDeliveryTransitionError(
                    delivery_id,
                    delivery.status,
                    new_status,
                )

            # Validate the order before changing either repository.
            # OrderService remains the single source of order rules.
            self._order_service.validate_status_change(
                user,
                delivery.order_id,
                order_status,
            )

            # Persist the delivery first.
            updated = self._deliveries.update(
                delivery.model_copy(
                    update={"status": new_status}
                )
            )

            try:
                # Apply the order transition through the existing
                # centralized service method.
                self._order_service.change_status(
                    user,
                    delivery.order_id,
                    order_status,
                )

            except Exception:
                # Restore the original delivery state if the
                # associated order update fails.
                self._deliveries.update(delivery)
                raise

            return updated


    # ---- checks ----

    @staticmethod
    def _check_owner_or_admin(user: User, order: Order) -> None:
        """Only an admin or the restaurant owner may manage a delivery."""

        if not can_manage_restaurant(user, order.restaurant_id):
            raise DeliveryNotAllowedError(
                "Only an admin or the restaurant's owner can manage this delivery"
            )

    @staticmethod
    def _check_may_view(
        user: User, order: Order, delivery: Delivery | None
    ) -> None:
        """Allow order viewers and the assigned delivery driver."""

        # Customers, owners and admins use shared order access rules.
        if can_view_order(user, order):
            return

        # Delivery-specific access for the assigned driver.
        if (
            user.role == UserRole.driver
            and delivery is not None
            and delivery.driver_id == user.id
        ):
            return

        raise DeliveryNotAllowedError(
            "You do not have permission to view this delivery"
        )

    def _require_active_driver(self, driver_id: int) -> None:
        """Require an existing, active account with the driver role."""

        message = f"User {driver_id} is not an active driver"

        try:
            driver = self._users.get(driver_id)
        except UserNotFoundError as exc:
            raise NotADriverError(message) from exc

        if driver.role != UserRole.driver:
            raise NotADriverError(message)

        # Reuse the active-account check with the delivery error type.
        require_active_account(
            driver,
            NotADriverError,
            message,
        )