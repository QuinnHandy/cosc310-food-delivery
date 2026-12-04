"""Per-file locking for JSON writes (#166), tested with real threads on temporary data.

Limit: the lock is per process. Two server processes writing the same file would not share it.
"""

import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.config import PROJECT_ROOT
from app.repositories.json_store import _lock_for
from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order import OrderStatus
from app.services.customer_service import CustomerService
from app.services.order_service import InvalidStatusTransitionError, OrderService
from app.services.restaurant_service import RestaurantService
from test_order_service import make_draft

THREADS = 25


def run_together(task, count):
    """Runs task(i) on `count` threads that all start at the same moment. Returns the results."""
    barrier = threading.Barrier(count)

    def start(i):
        barrier.wait()
        return task(i)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(start, range(count)))


def test_concurrent_adds_lose_no_orders(tmp_path):
    repo = OrderRepository(tmp_path / "orders.json")
    orders = run_together(lambda _: repo.add(make_draft()), THREADS)

    assert len({o.id for o in orders}) == THREADS  # every ID handed out once
    stored = OrderRepository(tmp_path / "orders.json").list_all()  # fresh reader
    assert sorted(o.id for o in stored) == list(range(1, THREADS + 1))


@pytest.fixture
def service_env(tmp_path):
    for name in ("restaurants.json", "users.json"):
        shutil.copy(PROJECT_ROOT / "data" / name, tmp_path / name)
    restaurants = RestaurantRepository(tmp_path / "restaurants.json")
    users = UserRepository(tmp_path / "users.json", restaurants)
    orders = OrderRepository(tmp_path / "orders.json")
    service = OrderService(orders, CustomerService(users), RestaurantService(restaurants))
    return service, orders, users


def test_two_owners_racing_to_accept_the_same_order_only_one_wins(service_env):
    service, orders, users = service_env
    order = orders.add(make_draft(customer_id=4))
    owner = users.get(2)  # owns restaurant 1
    admin = users.get(1)

    def accept(i):
        actor = owner if i % 2 == 0 else admin
        try:
            return service.change_status(actor, order.id, OrderStatus.accepted)
        except InvalidStatusTransitionError as error:
            return error

    results = run_together(accept, 8)
    winners = [r for r in results if not isinstance(r, InvalidStatusTransitionError)]
    losers = [r for r in results if isinstance(r, InvalidStatusTransitionError)]
    assert len(winners) == 1 and len(losers) == 7
    final = orders.get_by_id(order.id)
    assert [h.status for h in final.status_history] == [OrderStatus.placed, OrderStatus.accepted]


def test_the_same_path_always_gets_the_same_lock(tmp_path):
    path = tmp_path / "orders.json"
    assert _lock_for(path) is _lock_for(tmp_path / "." / "orders.json")
    assert _lock_for(path) is not _lock_for(tmp_path / "other.json")


def test_locked_block_can_call_locking_methods_without_deadlock(tmp_path):
    repo = OrderRepository(tmp_path / "orders.json")
    with repo.locked():
        order = repo.add(make_draft())  # add() takes the same lock again
        repo.update_status(order.id, OrderStatus.accepted, changed_by=1)
    assert repo.get_by_id(order.id).status == OrderStatus.accepted
