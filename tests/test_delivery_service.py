"""DeliveryService (#153-#157) without the API: the save order and the compensating step.

Seed users: admin 1, owner 2 (restaurant 1), Alice 4, driver1 7, driver2 8.
"""

import shutil

import pytest

from app.core.config import PROJECT_ROOT
from app.core.errors import DataAccessError
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.delivery import DeliveryStatus
from app.schemas.order import OrderStatus
from app.services.customer_service import CustomerService
from app.services.delivery_service import (
    DELIVERY_TRANSITIONS,
    DeliveryNotAllowedError,
    DeliveryService,
    InvalidDeliveryTransitionError,
    NoDeliveryAddressError,
)
from app.services.order_service import STATUS_TRANSITIONS, OrderService
from app.services.restaurant_service import RestaurantService
from test_order_service import make_draft

S = OrderStatus
D = DeliveryStatus


class FailingOrderRepository(OrderRepository):
    """Saves nothing on a status change: the order write fails like a full disk would."""

    def update_status(self, order_id, new_status, changed_by):
        raise DataAccessError("disk full")


def build(tmp_path, order_repository_class=OrderRepository):
    for name in ("restaurants.json", "users.json"):
        shutil.copy(PROJECT_ROOT / "data" / name, tmp_path / name)
    restaurants = RestaurantRepository(tmp_path / "restaurants.json")
    users = UserRepository(tmp_path / "users.json", restaurants)
    orders = order_repository_class(tmp_path / "orders.json")
    deliveries = DeliveryRepository(tmp_path / "deliveries.json")
    order_service = OrderService(
        orders, CustomerService(users), RestaurantService(restaurants), deliveries
    )
    service = DeliveryService(deliveries, orders, order_service, users)
    return service, orders, deliveries, users


def ready_order(orders, status=S.ready_for_pickup):
    order = orders.add(make_draft())
    # Write straight to the file so FailingOrderRepository can still be seeded.
    return OrderRepository.update_status(orders, order.id, status, changed_by=1)


# ---- the table ----


def test_every_delivery_step_is_an_order_step_a_driver_may_make():
    previous = {D.picked_up: S.ready_for_pickup, D.delivered: S.out_for_delivery}
    for (_, new), order_status in DELIVERY_TRANSITIONS.items():
        assert "driver" in STATUS_TRANSITIONS[(previous[new], order_status)]


# ---- the happy path, saved in both files ----


def test_pickup_and_delivery_move_the_order(tmp_path):
    service, orders, deliveries, users = build(tmp_path)
    order = ready_order(orders)
    delivery = service.create_for_order(users.get(2), order.id)
    service.assign_driver(users.get(2), delivery.id, 7)

    service.update_status(users.get(7), delivery.id, D.picked_up)
    assert orders.get_by_id(order.id).status == S.out_for_delivery
    assert deliveries.get_by_id(delivery.id).status == D.picked_up

    service.update_status(users.get(7), delivery.id, D.delivered)
    assert orders.get_by_id(order.id).status == S.delivered
    assert deliveries.get_by_id(delivery.id).status == D.delivered
    assert deliveries.get_active_by_order_id(order.id) is None


# ---- a failed order save leaves both as they were (#156, #157) ----


def test_failed_order_save_on_pickup_puts_the_delivery_back(tmp_path):
    service, orders, deliveries, users = build(tmp_path, FailingOrderRepository)
    order = ready_order(orders)
    delivery = service.create_for_order(users.get(1), order.id)
    service.assign_driver(users.get(1), delivery.id, 7)

    with pytest.raises(DataAccessError):
        service.update_status(users.get(7), delivery.id, D.picked_up)

    assert deliveries.get_by_id(delivery.id).status == D.assigned
    assert orders.get_by_id(order.id).status == S.ready_for_pickup


def test_failed_order_save_on_delivery_puts_the_delivery_back(tmp_path):
    service, orders, deliveries, users = build(tmp_path, FailingOrderRepository)
    order = ready_order(orders, S.out_for_delivery)
    delivery = deliveries.add(order.id, order.delivery_address)
    deliveries.update(delivery.model_copy(update={"driver_id": 7, "status": D.picked_up}))

    with pytest.raises(DataAccessError):
        service.update_status(users.get(7), delivery.id, D.delivered)

    reloaded = deliveries.get_by_id(delivery.id)
    assert (reloaded.status, reloaded.driver_id) == (D.picked_up, 7)
    assert orders.get_by_id(order.id).status == S.out_for_delivery



@pytest.mark.parametrize(
    "order_status, delivery_status, requested_status",
    [
        (S.preparing, D.assigned, D.picked_up),
        (S.ready_for_pickup, D.picked_up, D.delivered),
    ],
)
def test_invalid_order_transition_is_rejected_before_any_write(
    tmp_path,
    monkeypatch,
    order_status,
    delivery_status,
    requested_status,
):
    """Invalid order transitions must cause no writes (#165)."""

    from app.services.order_service import InvalidStatusTransitionError

    service, orders, deliveries, users = build(tmp_path)

    # Simulate inconsistent workflow data that must be rejected.
    order = ready_order(orders, order_status)

    delivery = deliveries.add(
        order.id,
        order.delivery_address,
    )

    deliveries.update(
        delivery.model_copy(
            update={
                "driver_id": 7,
                "status": delivery_status,
            }
        )
    )

    order_file = tmp_path / "orders.json"
    delivery_file = tmp_path / "deliveries.json"

    order_before = order_file.read_bytes()
    delivery_before = delivery_file.read_bytes()

    def unexpected_write(*args, **kwargs):
        """Fail immediately if validation attempts a write."""

        pytest.fail(
            "Invalid transition attempted a repository write"
        )

    # Neither repository should be written to during validation.
    monkeypatch.setattr(
        deliveries, "update", unexpected_write
    )

    monkeypatch.setattr(
        orders, "update_status", unexpected_write
    )

    with pytest.raises(InvalidStatusTransitionError) as error:
        service.update_status(
            users.get(7),
            delivery.id,
            requested_status,
        )

    assert error.value.code == "conflict"

    # Both persisted files must remain byte-for-byte identical.
    assert order_file.read_bytes() == order_before
    assert delivery_file.read_bytes() == delivery_before

    assert orders.get_by_id(order.id).status == order_status

    assert (
        deliveries.get_by_id(delivery.id).status
        == delivery_status
    )



# ---- checks ----


def test_wrong_driver_is_refused_before_the_transition_check(tmp_path):
    service, orders, deliveries, users = build(tmp_path)
    order = ready_order(orders)
    delivery = deliveries.add(order.id, order.delivery_address)
    with pytest.raises(DeliveryNotAllowedError):
        service.update_status(users.get(8), delivery.id, D.delivered)


def test_skipping_pickup_is_an_invalid_transition(tmp_path):
    service, orders, deliveries, users = build(tmp_path)
    order = ready_order(orders)
    delivery = deliveries.add(order.id, order.delivery_address)
    with pytest.raises(InvalidDeliveryTransitionError):
        service.update_status(users.get(1), delivery.id, D.delivered)


def test_order_without_an_address_cannot_get_a_delivery(tmp_path):
    service, orders, _, users = build(tmp_path)
    order = orders.add(make_draft().model_copy(update={"delivery_address": "  "}))
    order = orders.update_status(order.id, S.ready_for_pickup, changed_by=1)
    with pytest.raises(NoDeliveryAddressError):
        service.create_for_order(users.get(1), order.id)
