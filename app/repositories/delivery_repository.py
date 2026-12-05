
"""JSON-backed delivery repository (#152).

Handles delivery persistence using the shared JsonStore.
Authorization and status transition rules belong in the service layer.
"""

from datetime import datetime, timezone
from pathlib import Path

from app.core.errors import ConflictError, DataAccessError, NotFoundError
from app.repositories.json_store import JsonStore, next_id
from app.schemas.delivery import Delivery, DeliveryStatus


# Completed and cancelled deliveries are no longer active.
ACTIVE_STATUSES = frozenset({
    DeliveryStatus.created,
    DeliveryStatus.assigned,
    DeliveryStatus.picked_up,
})


class DeliveryNotFoundError(NotFoundError):
    """Raised when a delivery ID does not exist."""


class ActiveDeliveryExistsError(ConflictError):
    """Raised when an order already has an active delivery."""


class DeliveryRepository:
    """Reads and writes deliveries using the shared JSON store."""

    def __init__(self, delivery_file: Path) -> None:
        self._store = JsonStore(
            delivery_file,
            Delivery,
            "delivery",
            missing_ok=True,
        )

    def list_all(self) -> list[Delivery]:
        """Return all stored deliveries and validate their integrity."""
        deliveries = self._store.load()
        self._store.require_unique_ids(deliveries)

        # Each order may have at most one active delivery.
        active_orders = [
            delivery.order_id
            for delivery in deliveries
            if delivery.status in ACTIVE_STATUSES
        ]

        if len(active_orders) != len(set(active_orders)):
            raise DataAccessError(
                "Delivery data contains multiple active deliveries "
                "for the same order"
            )

        return deliveries

    def get_by_id(self, delivery_id: int) -> Delivery:
        """Return a delivery by ID or raise a not-found error."""
        for delivery in self.list_all():
            if delivery.id == delivery_id:
                return delivery

        raise DeliveryNotFoundError(
            f"Delivery {delivery_id} not found"
        )

    def get_active_by_order_id(
        self, order_id: int
    ) -> Delivery | None:
        """Return the order's active delivery, if one exists."""
        for delivery in self.list_all():
            if (
                delivery.order_id == order_id
                and delivery.status in ACTIVE_STATUSES
            ):
                return delivery

        return None

    def list_for_order(self, order_id: int) -> list[Delivery]:
        """Return every delivery for an order, newest first (#155)."""
        deliveries = [
            delivery
            for delivery in self.list_all()
            if delivery.order_id == order_id
        ]

        return sorted(
            deliveries,
            key=lambda delivery: delivery.id,
            reverse=True,
        )

    def locked(self):
        """Hold the delivery file's lock across several calls (#156, #157).

        DeliveryService uses this so that a read, its checks and the
        write are one step that no other request can interleave with.
        """
        return self._store.locked()

    def list_by_driver(self, driver_id: int) -> list[Delivery]:
        """Return deliveries assigned to a driver, newest first."""
        deliveries = [
            delivery
            for delivery in self.list_all()
            if delivery.driver_id == driver_id
        ]

        return sorted(
            deliveries,
            key=lambda delivery: delivery.id,
            reverse=True,
        )

    def add(
        self, order_id: int, delivery_address: str
    ) -> Delivery:
        """Create an unassigned delivery with a unique ID."""
        # Serialize the complete operation (#166).
        with self._store.locked():
            deliveries = self.list_all()

            # Prevent multiple active deliveries for the same order.
            if any(
                delivery.order_id == order_id
                and delivery.status in ACTIVE_STATUSES
                for delivery in deliveries
            ):
                raise ActiveDeliveryExistsError(
                    f"Order {order_id} already has an active delivery"
                )

            now = datetime.now(timezone.utc)

            delivery = Delivery(
                id=next_id(deliveries),
                order_id=order_id,
                delivery_address=delivery_address,
                created_at=now,
                updated_at=now,
            )

            # JsonStore handles serialization and atomic file replacement.
            self._store.save([*deliveries, delivery])

            return delivery

    def update(self, delivery: Delivery) -> Delivery:
        """Update a delivery's driver and status.

        Preserve its original ID, order, address and creation time.
        The service layer determines whether a transition is allowed.
        """
        # Serialize the complete operation (#166).
        with self._store.locked():
            deliveries = self.list_all()

            for index, existing in enumerate(deliveries):
                if existing.id != delivery.id:
                    continue

                # Only the driver, status and update time are mutable.
                updated = Delivery.model_validate({
                    **existing.model_dump(),
                    "driver_id": delivery.driver_id,
                    "status": delivery.status,
                    "updated_at": datetime.now(timezone.utc),
                })

                # Updating a record must not create duplicate active deliveries.
                if updated.status in ACTIVE_STATUSES and any(
                    other.id != updated.id
                    and other.order_id == updated.order_id
                    and other.status in ACTIVE_STATUSES
                    for other in deliveries
                ):
                    raise ActiveDeliveryExistsError(
                        f"Order {updated.order_id} already "
                        "has an active delivery"
                    )

                deliveries[index] = updated
                self._store.save(deliveries)

                return updated

            raise DeliveryNotFoundError(
                f"Delivery {delivery.id} not found"
            )
