"""Order status transitions and history (#146), tested on temporary data without the API.

Seed users: admin 1, owner 2 (restaurant 1), owner 3 (restaurant 2), Alice 4, Bob 5.
Every order here is Alice's, from restaurant 1.
"""

import json
import shutil

import pytest

from app.core.config import PROJECT_ROOT
from app.core.errors import ConflictError, ForbiddenError
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderNotFoundError, OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.delivery import DeliveryStatus
from app.schemas.order import OrderDraft, OrderLine, OrderStatus
from app.schemas.user import UserRole
from app.services.customer_service import CustomerService
from app.services.order_service import (
    STATUS_TRANSITIONS,
    InvalidStatusTransitionError,
    OrderService,
    OrderStatusNotAllowedError,
)
from app.services.restaurant_service import RestaurantService

S = OrderStatus
SEEDED_USER_IDS = {"admin": 1, "restaurant_owner": 2, "customer": 4, "driver": 7, "driver2": 8}


def make_draft(customer_id=4, restaurant_id=1) -> OrderDraft:
    return OrderDraft(
        customer_id=customer_id,
        restaurant_id=restaurant_id,
        restaurant_name="Golden Dragon",
        items=[
            OrderLine(menu_item_id=1, name="Kung Pao Chicken", unit_price=15.5, quantity=2, line_total=31.0)
        ],
        subtotal=31.0,
        delivery_fee=4.99,
        total=35.99,
        delivery_address="123 Main St, Kelowna, BC",
    )


@pytest.fixture
def env(tmp_path):
    for name in ("restaurants.json", "users.json"):
        shutil.copy(PROJECT_ROOT / "data" / name, tmp_path / name)
    restaurants = RestaurantRepository(tmp_path / "restaurants.json")
    users = UserRepository(tmp_path / "users.json", restaurants)
    orders = OrderRepository(tmp_path / "orders.json")
    deliveries = DeliveryRepository(tmp_path / "deliveries.json")
    service = OrderService(
        orders, CustomerService(users), RestaurantService(restaurants), deliveries
    )

    def order_in(status: OrderStatus, **draft_args):
        """A new order already at `status` (set directly in storage, skipping the rules).

        Every order gets a delivery assigned to driver 7, so the driver may touch it.
        """
        order = orders.add(make_draft(**draft_args))
        if status != S.placed:
            order = orders.update_status(order.id, status, changed_by=1)
        delivery = deliveries.add(order.id, order.delivery_address)
        deliveries.update(
            delivery.model_copy(update={"driver_id": 7, "status": DeliveryStatus.assigned})
        )
        return order

    def user(role: str):
        return users.get(SEEDED_USER_IDS[role])

    return service, orders, users, order_in, user


# ---- the table itself ----


def test_table_only_uses_known_roles():
    known = {role.value for role in UserRole}
    for roles in STATUS_TRANSITIONS.values():
        assert roles <= known


def test_nothing_leaves_a_final_status():
    assert not [pair for pair in STATUS_TRANSITIONS if pair[0] in (S.delivered, S.cancelled)]


# ---- every valid transition, with every role allowed to make it ----

VALID_CASES = [
    (current, new, role)
    for (current, new), roles in STATUS_TRANSITIONS.items()
    for role in sorted(roles)
]


@pytest.mark.parametrize(
    "current, new, role", VALID_CASES, ids=[f"{c.value}->{n.value}-{r}" for c, n, r in VALID_CASES]
)
def test_allowed_change_updates_status_and_appends_history(env, current, new, role):
    service, orders, _, order_in, user = env
    order = order_in(current)
    actor = user(role)

    updated = service.change_status(actor, order.id, new)

    assert updated.status == new
    assert len(updated.status_history) == len(order.status_history) + 1
    last = updated.status_history[-1]
    assert (last.status, last.changed_by) == (new, actor.id)
    assert last.changed_at.tzinfo is not None
    assert orders.get_by_id(order.id) == updated  # it was saved


def test_full_happy_path_builds_the_whole_history(env):
    service, _, _, order_in, user = env
    order = order_in(S.placed)
    owner, driver = user("restaurant_owner"), user("driver")
    for new, actor in [
        (S.accepted, owner),
        (S.preparing, owner),
        (S.ready_for_pickup, owner),
        (S.out_for_delivery, driver),
        (S.delivered, driver),
    ]:
        order = service.change_status(actor, order.id, new)
    assert [(h.status, h.changed_by) for h in order.status_history] == [
        (S.placed, 4), (S.accepted, 2), (S.preparing, 2), (S.ready_for_pickup, 2),
        (S.out_for_delivery, 7), (S.delivered, 7),
    ]


# ---- invalid transitions: 409 naming both statuses ----

INVALID_CASES = [
    (S.placed, S.preparing),  # skips a step
    (S.accepted, S.ready_for_pickup),  # skips a step
    (S.placed, S.delivered),  # skips to the end
    (S.preparing, S.accepted),  # backwards
    (S.out_for_delivery, S.ready_for_pickup),  # backwards
    (S.placed, S.placed),  # no change
    (S.preparing, S.cancelled),  # too late to cancel
    (S.out_for_delivery, S.cancelled),  # too late to cancel
    *[(S.delivered, new) for new in S if new != S.delivered],  # final
    *[(S.cancelled, new) for new in S if new != S.cancelled],  # final
    (S.delivered, S.delivered),
    (S.cancelled, S.cancelled),
]


@pytest.mark.parametrize(
    "current, new", INVALID_CASES, ids=[f"{c.value}->{n.value}" for c, n in INVALID_CASES]
)
def test_invalid_change_is_a_conflict_naming_both_statuses(env, current, new):
    service, orders, _, order_in, user = env
    order = order_in(current)
    with pytest.raises(InvalidStatusTransitionError) as error:
        service.change_status(user("admin"), order.id, new)
    assert isinstance(error.value, ConflictError)  # -> 409
    assert f"'{current.value}'" in str(error.value) and f"'{new.value}'" in str(error.value)
    assert orders.get_by_id(order.id) == order  # nothing saved


def test_final_status_is_409_even_for_a_role_that_could_never_make_it(env):
    service, _, _, order_in, user = env
    order = order_in(S.delivered)
    with pytest.raises(InvalidStatusTransitionError):
        service.change_status(user("customer"), order.id, S.accepted)


# ---- valid transition, wrong user: 403 ----

WRONG_ROLE_CASES = [
    (S.placed, S.accepted, "customer"),
    (S.placed, S.accepted, "driver"),
    (S.preparing, S.ready_for_pickup, "driver"),
    (S.ready_for_pickup, S.out_for_delivery, "restaurant_owner"),
    (S.ready_for_pickup, S.out_for_delivery, "customer"),
    (S.out_for_delivery, S.delivered, "restaurant_owner"),
    (S.placed, S.cancelled, "driver"),
]


@pytest.mark.parametrize("current, new, role", WRONG_ROLE_CASES)
def test_role_not_allowed_for_a_valid_change_is_forbidden(env, current, new, role):
    service, orders, _, order_in, user = env
    order = order_in(current)
    with pytest.raises(OrderStatusNotAllowedError) as error:
        service.change_status(user(role), order.id, new)
    assert isinstance(error.value, ForbiddenError)  # -> 403
    assert orders.get_by_id(order.id) == order


@pytest.mark.parametrize("new", [S.accepted, S.cancelled])
def test_owner_of_another_restaurant_is_forbidden(env, new):
    service, _, users, order_in, _ = env
    order = order_in(S.placed)  # restaurant 1
    with pytest.raises(OrderStatusNotAllowedError):
        service.change_status(users.get(3), order.id, new)  # owns restaurant 2


def test_customer_cannot_cancel_someone_elses_order(env):
    service, _, users, order_in, _ = env
    order = order_in(S.placed)  # Alice's
    with pytest.raises(OrderStatusNotAllowedError):
        service.change_status(users.get(5), order.id, S.cancelled)  # Bob


def test_unknown_order_is_not_found(env):
    service, _, _, _, user = env
    with pytest.raises(OrderNotFoundError):
        service.change_status(user("admin"), 99, S.accepted)


def test_repository_update_of_unknown_order_is_not_found(env):
    _, orders, _, _, _ = env
    with pytest.raises(OrderNotFoundError):
        orders.update_status(99, S.accepted, changed_by=1)


# ---- the snapshot never changes ----


def test_status_change_leaves_the_snapshot_untouched(env):
    service, orders, _, order_in, user = env
    order = order_in(S.placed)
    updated = service.change_status(user("restaurant_owner"), order.id, S.accepted)
    snapshot_fields = set(order.model_dump()) - {"status", "status_history"}
    assert updated.model_dump(include=snapshot_fields) == order.model_dump(include=snapshot_fields)
    reloaded = orders.get_by_id(order.id)
    assert reloaded.model_dump(include=snapshot_fields) == order.model_dump(include=snapshot_fields)


def test_status_change_leaves_other_orders_untouched(env):
    service, orders, _, order_in, user = env
    first, second = order_in(S.placed), order_in(S.placed)
    service.change_status(user("restaurant_owner"), first.id, S.accepted)
    assert orders.get_by_id(second.id) == second


# ---- history on new and old orders ----


def test_new_order_starts_with_one_placed_entry(env):
    _, orders, _, _, _ = env
    order = orders.add(make_draft())
    assert len(order.status_history) == 1
    entry = order.status_history[0]
    assert (entry.status, entry.changed_by, entry.changed_at) == (S.placed, 4, order.created_at)


def test_old_order_without_history_still_loads_and_can_change(env, tmp_path):
    service, orders, _, _, user = env
    old = {
        "id": 1, "customer_id": 4, "restaurant_id": 1, "restaurant_name": "Golden Dragon", "status": "placed",
        "items": [{"menu_item_id": 1, "name": "X", "unit_price": 1.0, "quantity": 1, "line_total": 1.0}],
        "subtotal": 1.0, "delivery_fee": 4.99, "total": 5.99,
        "delivery_address": "", "created_at": "2026-11-20T10:00:00Z",
    }
    (tmp_path / "orders.json").write_text(json.dumps([old]))
    assert orders.get_by_id(1).status_history == []

    updated = service.change_status(user("admin"), 1, S.accepted)
    assert [h.status for h in updated.status_history] == [S.accepted]


# ---- ownership is checked before the table (PR #203 review) ----


def test_customer_probing_another_customers_delivered_order_gets_403_not_409(env):
    service, orders, users, order_in, _ = env
    order = order_in(S.delivered)  # Alice's
    with pytest.raises(OrderStatusNotAllowedError) as error:
        service.change_status(users.get(5), order.id, S.cancelled)  # Bob
    assert not isinstance(error.value, InvalidStatusTransitionError)
    assert "'delivered'" not in str(error.value)  # the 403 does not reveal the status
    assert orders.get_by_id(order.id) == order


def test_owner_of_another_restaurant_gets_403_not_409_on_a_final_order(env):
    service, _, users, order_in, _ = env
    order = order_in(S.cancelled)  # restaurant 1
    with pytest.raises(OrderStatusNotAllowedError):
        service.change_status(users.get(3), order.id, S.accepted)  # owns restaurant 2


def test_owner_of_the_right_restaurant_still_gets_409_on_a_final_order(env):
    service, _, users, order_in, _ = env
    order = order_in(S.delivered)  # restaurant 1
    with pytest.raises(InvalidStatusTransitionError):
        service.change_status(users.get(2), order.id, S.accepted)  # owns restaurant 1


# ---- drivers: only orders on a delivery assigned to them (#156, #157) ----


@pytest.mark.parametrize(
    "current, new", [(S.ready_for_pickup, S.out_for_delivery), (S.out_for_delivery, S.delivered)]
)
def test_driver_not_assigned_to_the_delivery_is_forbidden(env, current, new):
    service, orders, _, order_in, user = env
    order = order_in(current)  # assigned to driver 7
    with pytest.raises(OrderStatusNotAllowedError) as error:
        service.change_status(user("driver2"), order.id, new)
    assert "assigned to you" in str(error.value)
    assert orders.get_by_id(order.id) == order


def test_unassigned_driver_gets_403_not_409_on_a_final_order(env):
    service, _, _, order_in, user = env
    order = order_in(S.delivered)
    with pytest.raises(OrderStatusNotAllowedError):
        service.change_status(user("driver2"), order.id, S.out_for_delivery)


def test_assigned_driver_still_gets_409_on_a_final_order(env):
    service, _, _, order_in, user = env
    order = order_in(S.delivered)
    with pytest.raises(InvalidStatusTransitionError):
        service.change_status(user("driver"), order.id, S.out_for_delivery)


def test_driver_of_a_cancelled_delivery_is_forbidden(env, tmp_path):
    service, _, _, order_in, user = env
    order = order_in(S.ready_for_pickup)
    deliveries = DeliveryRepository(tmp_path / "deliveries.json")
    delivery = deliveries.list_for_order(order.id)[0]
    deliveries.update(delivery.model_copy(update={"status": DeliveryStatus.cancelled}))
    with pytest.raises(OrderStatusNotAllowedError):
        service.change_status(user("driver"), order.id, S.out_for_delivery)


def test_without_deliveries_no_driver_may_touch_an_order(env, tmp_path):
    _, orders, users, order_in, user = env
    restaurants = RestaurantRepository(tmp_path / "restaurants.json")
    bare = OrderService(orders, CustomerService(users), RestaurantService(restaurants))
    order = order_in(S.ready_for_pickup)
    with pytest.raises(OrderStatusNotAllowedError):
        bare.change_status(user("driver"), order.id, S.out_for_delivery)
