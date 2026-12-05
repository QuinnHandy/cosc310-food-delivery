"""Checks the data baked into the Docker image (#194).

demo-data/ is what the TA starts from, so a broken file there fails the M3 Docker gate even
when every other test passes (the other tests use data/). These tests load each file through
the app's own repositories and rules, then sign in as each role through the API, always on a
temporary copy so the committed files are never changed.
"""

import shutil
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.config import PROJECT_ROOT, settings
from app.core.security import verify_password
from app.main import app
from app.repositories.menu_repository import MenuRepository
from app.repositories.delivery_repository import DeliveryRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order import OrderStatus
from app.schemas.user import UserRole
from app.services.order_service import STATUS_TRANSITIONS

DEMO_DIR = PROJECT_ROOT / "demo-data"
DEMO_PASSWORD = "Password123!"  # listed in the README; demo only


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """A temporary copy of demo-data/ with the app pointed at it."""
    data_dir = tmp_path / "data"
    shutil.copytree(DEMO_DIR, data_dir)
    monkeypatch.setattr(settings, "data_dir", data_dir)
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    restaurants = RestaurantRepository(data_dir / "restaurants.json")
    return {
        "dir": data_dir,
        "restaurants": restaurants,
        "menus": MenuRepository(data_dir / "menus.json", restaurants),
        "users": UserRepository(data_dir / "users.json", restaurants),
        "orders": OrderRepository(data_dir / "orders.json"),
        "deliveries": DeliveryRepository(data_dir / "deliveries.json"),
    }


def money(value: float) -> Decimal:
    return Decimal(str(value))


# ---- accounts ----


def test_every_role_has_an_active_demo_account(demo):
    active_roles = {u.role for u in demo["users"].list_all() if u.is_active}
    assert set(UserRole) <= active_roles


def test_every_demo_account_uses_the_password_in_the_readme(demo):
    for user in demo["users"].list_all():
        assert verify_password(DEMO_PASSWORD, user.password_hash), user.email


def test_there_is_a_deactivated_customer_to_show_rejected_access(demo):
    assert any(
        u.role == UserRole.customer and not u.is_active for u in demo["users"].list_all()
    )


def test_readme_lists_the_demo_password_and_every_account():
    readme = (PROJECT_ROOT / "README.md").read_text()
    assert DEMO_PASSWORD in readme
    users = UserRepository(DEMO_DIR / "users.json", RestaurantRepository(DEMO_DIR / "restaurants.json"))
    for user in users.list_all():
        assert user.email in readme, f"{user.email} is not listed in the README"


# ---- restaurants and menus ----


def test_every_restaurant_has_a_menu_with_items(demo):
    for restaurant in demo["restaurants"].list_all():
        assert demo["menus"].get_menu(restaurant.id).items, restaurant.name


def test_an_owned_restaurant_has_an_available_item_to_mark_unavailable_and_reprice(demo):
    owned = {u.restaurant_id for u in demo["users"].list_all() if u.role == UserRole.restaurant_owner}
    assert any(
        item.is_available for rid in owned for item in demo["menus"].get_menu(rid).items
    )


def test_some_item_is_already_unavailable(demo):
    restaurants = demo["restaurants"].list_all()
    assert any(
        not item.is_available for r in restaurants for item in demo["menus"].get_menu(r.id).items
    )


# ---- orders ----


def test_orders_cover_every_status(demo):
    statuses = {order.status for order in demo["orders"].list_all()}
    assert statuses == set(OrderStatus)


def test_order_ids_are_unique_and_in_time_order(demo):
    orders = sorted(demo["orders"].list_all(), key=lambda o: o.id)
    assert len({o.id for o in orders}) == len(orders)
    assert [o.created_at for o in orders] == sorted(o.created_at for o in orders)


def test_orders_reference_real_customers_restaurants_and_menu_items(demo):
    users = {u.id: u for u in demo["users"].list_all()}
    restaurants = {r.id: r for r in demo["restaurants"].list_all()}
    for order in demo["orders"].list_all():
        assert users[order.customer_id].role == UserRole.customer
        assert restaurants[order.restaurant_id].name == order.restaurant_name
        assert order.delivery_address == users[order.customer_id].delivery_address
        assert order.customer_name == users[order.customer_id].name
        assert order.customer_phone == users[order.customer_id].phone
        for line in order.items:
            item = demo["menus"].get_item(line.menu_item_id)
            assert item.restaurant_id == order.restaurant_id
            assert item.name == line.name


def test_order_totals_add_up(demo):
    for order in demo["orders"].list_all():
        for line in order.items:
            assert money(line.line_total) == money(line.unit_price) * line.quantity
        subtotal = sum(money(line.line_total) for line in order.items)
        assert money(order.subtotal) == subtotal, order.id
        assert money(order.total) == subtotal + money(order.delivery_fee), order.id
        assert money(order.delivery_fee) == settings.delivery_fee


def test_every_status_history_follows_the_transition_rules(demo):
    """Each step must be one STATUS_TRANSITIONS allows, made by a user whose role allows it,
    so the seeded orders are ones the app itself could have produced. Pickup and delivery are
    made by the demo drivers."""
    users = {u.id: u for u in demo["users"].list_all()}
    for order in demo["orders"].list_all():
        history = order.status_history
        assert history[0].status == OrderStatus.placed
        assert history[0].changed_by == order.customer_id
        assert history[0].changed_at == order.created_at
        assert history[-1].status == order.status
        for before, after in zip(history, history[1:]):
            allowed = STATUS_TRANSITIONS.get((before.status, after.status))
            assert allowed, f"order {order.id}: {before.status.value} -> {after.status.value}"
            actor = users[after.changed_by]
            assert actor.role.value in allowed, f"order {order.id}: {actor.email}"
            if actor.role == UserRole.restaurant_owner:
                assert actor.restaurant_id == order.restaurant_id
            if actor.role == UserRole.customer:
                assert actor.id == order.customer_id
            assert after.changed_at > before.changed_at


def test_an_order_keeps_a_price_that_has_since_changed(demo):
    """Shows the snapshot rule in the demo: an old order still has the price paid."""
    assert any(
        line.unit_price != demo["menus"].get_item(line.menu_item_id).price
        for order in demo["orders"].list_all()
        for line in order.items
    )


# ---- end to end: the API serves the demo data ----


def sign_in(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert response.status_code == 200, (email, response.text)
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_each_active_account_can_sign_in_and_see_its_orders(demo):
    client = TestClient(app)
    for user in demo["users"].list_all():
        if not user.is_active:
            continue
        headers = sign_in(client, user.email)
        if user.role == UserRole.customer:
            response = client.get("/customers/me/orders", headers=headers)
            assert response.status_code == 200
            assert response.json(), f"{user.email} has no orders to show"
        elif user.role == UserRole.restaurant_owner:
            response = client.get(f"/restaurants/{user.restaurant_id}/orders", headers=headers)
            assert response.status_code == 200
            assert response.json(), f"{user.email}'s restaurant has no orders to show"
        elif user.role == UserRole.admin:
            for restaurant in demo["restaurants"].list_all():
                url = f"/restaurants/{restaurant.id}/orders"
                assert client.get(url, headers=headers).status_code == 200
        else:  # driver: signs in, but has no customer or restaurant pages (#151)
            assert user.role == UserRole.driver
            assert client.get("/customers/me/orders", headers=headers).status_code == 403


def test_the_deactivated_demo_customer_cannot_sign_in(demo):
    client = TestClient(app)
    for user in demo["users"].list_all():
        if not user.is_active:
            response = client.post(
                "/auth/login", json={"email": user.email, "password": DEMO_PASSWORD}
            )
            assert response.status_code in (401, 403)


def test_demo_drivers_made_the_delivery_steps(demo):
    users = {u.id: u for u in demo["users"].list_all()}
    driver_steps = [
        step
        for order in demo["orders"].list_all()
        for step in order.status_history
        if step.status in (OrderStatus.out_for_delivery, OrderStatus.delivered)
    ]
    assert driver_steps
    assert {users[step.changed_by].role for step in driver_steps} == {UserRole.driver}


# ---- deliveries (#173) ----


def test_every_picked_up_or_delivered_order_has_a_matching_delivery(demo):
    """The driver page lists deliveries, not orders, so each order a driver moved needs one,
    with the same driver, the order's address and the status the order implies."""
    deliveries = {d.order_id: d for d in demo["deliveries"].list_all()}
    moved = [
        o for o in demo["orders"].list_all()
        if o.status in (OrderStatus.out_for_delivery, OrderStatus.delivered)
    ]
    assert moved
    assert set(deliveries) == {o.id for o in moved}
    for order in moved:
        delivery = deliveries[order.id]
        picked_up_by = next(
            s.changed_by for s in order.status_history if s.status == OrderStatus.out_for_delivery
        )
        expected = "delivered" if order.status == OrderStatus.delivered else "picked_up"
        assert delivery.driver_id == picked_up_by, order.id
        assert delivery.status.value == expected, order.id
        assert delivery.delivery_address == order.delivery_address, order.id


def test_driver2_can_finish_the_order_out_for_delivery(demo):
    client = TestClient(app)
    headers = sign_in(client, "driver2@foodapp.test")
    mine = client.get("/deliveries/me", headers=headers).json()
    active = [d for d in mine if d["status"] == "picked_up"]
    assert [d["order_id"] for d in active] == [8]

    response = client.patch(
        f"/deliveries/{active[0]['id']}/status", json={"status": "delivered"}, headers=headers
    )
    assert response.status_code == 200
    order = demo["orders"].get_by_id(8)
    assert order.status == OrderStatus.delivered
