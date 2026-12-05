
"""Concurrency regression tests for JSON persistence (#166).

Each repository instance must share the same per-file lock.
All writes occur in isolated temporary directories.
"""

import shutil
from datetime import datetime, timezone

import pytest

from app.core.config import PROJECT_ROOT
from app.repositories.cart_repository import CartRepository
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.menu_repository import MenuRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import Session
from app.schemas.menu import MenuItemCreate, MenuItemUpdate
from app.schemas.restaurant import RestaurantCreate
from app.schemas.user import UserCreateRecord, UserRole
from app.services.checkout_service import EmptyCartError

from test_checkout_service import env, fill_cart  # noqa: F401
from test_json_store_locking import run_together

THREADS = 12


@pytest.fixture
def seed_files(tmp_path):
    """Copy the required seed files into temporary storage."""

    for filename in (
        "restaurants.json",
        "menus.json",
        "users.json",
    ):
        shutil.copy(
            PROJECT_ROOT / "data" / filename,
            tmp_path / filename,
        )

    return tmp_path


def test_concurrent_restaurant_adds_lose_no_records(tmp_path):
    """Independent repositories must allocate unique restaurant IDs."""

    path = tmp_path / "restaurants.json"
    path.write_text("[]", encoding="utf-8")

    def add(i):
        return RestaurantRepository(path).add(
            RestaurantCreate(
                name=f"Restaurant {i}",
                cuisine="Italian",
            )
        )

    results = run_together(add, THREADS)
    stored = RestaurantRepository(path).list_all()

    assert len({r.id for r in results}) == THREADS
    assert len(stored) == THREADS

    assert {r.name for r in stored} == {
        f"Restaurant {i}" for i in range(THREADS)
    }


def test_concurrent_menu_adds_lose_no_records(seed_files):
    """Concurrent menu additions must preserve every item."""

    restaurants = RestaurantRepository(
        seed_files / "restaurants.json"
    )

    path = seed_files / "menus.json"

    before = MenuRepository(
        path, restaurants
    ).get_menu(1).items

    def add(i):
        return MenuRepository(path, restaurants).add_item(
            1,
            MenuItemCreate(
                name=f"Concurrent item {i}",
                price=10.0,
                category="Mains",
            ),
        )

    results = run_together(add, THREADS)

    stored = MenuRepository(
        path, restaurants
    ).get_menu(1).items

    assert len({item.id for item in results}) == THREADS
    assert len(stored) == len(before) + THREADS

    assert {item.name for item in stored}.issuperset(
        {f"Concurrent item {i}" for i in range(THREADS)}
    )


def test_concurrent_menu_updates_preserve_both_changes(seed_files):
    """Independent updates to different fields must not overwrite."""

    restaurants = RestaurantRepository(
        seed_files / "restaurants.json"
    )

    path = seed_files / "menus.json"

    changes = [
        MenuItemUpdate(price=29.99),
        MenuItemUpdate(name="Updated item"),
    ]

    def update(i):
        return MenuRepository(path, restaurants).update_item(
            1,
            1,
            changes[i],
        )

    run_together(update, 2)

    item = MenuRepository(
        path, restaurants
    ).get_item(1)

    assert item.price == 29.99
    assert item.name == "Updated item"


def test_concurrent_user_adds_lose_no_records(seed_files):
    """Concurrent registrations must preserve unique users."""

    restaurants = RestaurantRepository(
        seed_files / "restaurants.json"
    )

    path = seed_files / "users.json"

    before = UserRepository(
        path, restaurants
    ).list_all()

    def add(i):
        return UserRepository(path, restaurants).add(
            UserCreateRecord(
                email=f"concurrent{i}@example.test",
                password_hash="unused-test-hash",
                role=UserRole.customer,
                name=f"Customer {i}",
            )
        )

    results = run_together(add, THREADS)
    stored = UserRepository(path, restaurants).list_all()

    assert len({user.id for user in results}) == THREADS
    assert len(stored) == len(before) + THREADS

    assert {user.email for user in stored}.issuperset(
        {
            f"concurrent{i}@example.test"
            for i in range(THREADS)
        }
    )


def test_concurrent_session_adds_and_deletes(tmp_path):
    """Signing in and out concurrently must not lose sessions."""

    path = tmp_path / "sessions.json"

    def add(i):
        return SessionRepository(path).add(
            Session(
                token=f"test-token-{i}",
                user_id=4,
                created_at=datetime.now(timezone.utc),
            )
        )

    run_together(add, THREADS)

    repo = SessionRepository(path)

    # Every concurrent addition must remain stored.
    for i in range(THREADS):
        assert repo.get(f"test-token-{i}") is not None

    deleted = run_together(
        lambda i: SessionRepository(path).delete(
            f"test-token-{i}"
        ),
        THREADS,
    )

    assert all(deleted)

    # Every concurrent deletion must also be preserved.
    for i in range(THREADS):
        assert repo.get(f"test-token-{i}") is None


def test_concurrent_cart_adds_lose_no_records(tmp_path):
    """Concurrent cart creation must allocate unique IDs."""

    path = tmp_path / "carts.json"

    results = run_together(
        lambda i: CartRepository(path).add(i + 1),
        THREADS,
    )

    stored = CartRepository(path).list_all()

    assert len({cart.id for cart in results}) == THREADS
    assert len(stored) == THREADS

    assert {cart.customer_id for cart in stored} == set(
        range(1, THREADS + 1)
    )


def test_concurrent_delivery_adds_lose_no_records(tmp_path):
    """Different orders may create deliveries concurrently."""

    path = tmp_path / "deliveries.json"

    results = run_together(
        lambda i: DeliveryRepository(path).add(
            i + 1,
            "123 Main Street",
        ),
        THREADS,
    )

    stored = DeliveryRepository(path).list_all()

    assert len({d.id for d in results}) == THREADS
    assert len(stored) == THREADS

    assert {d.order_id for d in stored} == set(
        range(1, THREADS + 1)
    )


def test_concurrent_cart_item_additions_preserve_quantity(env):
    """Adding the same item concurrently must preserve all additions."""

    service = env["cart_service"]
    customer = env["alice"]

    run_together(
        lambda _: service.add_item(customer, 1, 1),
        THREADS,
    )

    cart = service.get_cart(customer)

    assert len(cart.items) == 1
    assert cart.items[0].quantity == THREADS

    # Concurrent cart creation must not create duplicate carts.
    assert len(env["carts"].list_all()) == 1


def test_concurrent_checkout_creates_only_one_order(env):
    """Only one successful checkout may consume an active cart."""

    fill_cart(env, (1, 2))

    def checkout(_):
        try:
            return env["checkout"].place_order(env["alice"])
        except EmptyCartError:
            return None

    results = run_together(checkout, 8)

    successful = [
        result for result in results
        if result is not None
    ]

    assert len(successful) == 1
    assert successful[0].cart_closed is True

    stored = env["orders"].list_all()

    assert len(stored) == 1
    assert stored[0].id == successful[0].order.id
