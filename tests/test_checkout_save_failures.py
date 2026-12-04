"""Checkout when storage fails (#164): through the service and through HTTP, on temporary data.

Saving the order fails -> 500 with the usual JSON error body, the cart is unchanged and no order
exists. Closing the cart fails after the order was saved -> the order is still placed (201 with
an X-Cart-Warning header), because an error would invite a second checkout.
"""

import pytest

from app.api.dependencies import get_cart_repository, get_order_repository
from app.core.errors import DataAccessError
from app.main import app
from app.repositories.cart_repository import CartRepository
from app.schemas.cart import CartStatus
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)
from test_checkout_service import env, fill_cart  # noqa: F401  (pytest fixture)

CLEAN_500 = {"detail": "Could not access application data", "code": "data_access_error"}


class FailingOrderRepository:
    """Stands in for OrderRepository when saving an order fails."""

    def add(self, draft):
        raise DataAccessError("disk full at /secret/path/orders.json")


class CartRepositoryThatCannotClose:
    """A real CartRepository whose save fails once a cart is being closed."""

    def __init__(self, real: CartRepository) -> None:
        self._real = real

    def save(self, cart):
        if cart.status == CartStatus.checked_out:
            raise DataAccessError("disk full at /secret/path/carts.json")
        return self._real.save(cart)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def override():
    """override(provider, value) swaps a dependency until the test ends."""
    changed = []

    def set_override(provider, value):
        app.dependency_overrides[provider] = lambda: value
        changed.append(provider)

    yield set_override
    for provider in changed:
        app.dependency_overrides.pop(provider, None)


def add_to_cart(app_data, item_id=1, quantity=2):
    response = app_data.client.post(
        "/cart/items",
        json={"menu_item_id": item_id, "quantity": quantity},
        headers=app_data.headers["customer"],
    )
    assert response.status_code == 200


def my_cart(app_data):
    return app_data.client.get("/cart", headers=app_data.headers["customer"]).json()


def my_orders(app_data):
    return app_data.client.get("/customers/me/orders", headers=app_data.headers["customer"]).json()


def checkout(app_data):
    return app_data.client.post("/checkout", headers=app_data.headers["customer"])


# ---- the order cannot be saved: through the API ----


def test_order_save_failure_returns_the_usual_error_body(app_data, override):
    add_to_cart(app_data)
    override(get_order_repository, FailingOrderRepository())
    response = checkout(app_data)
    assert response.status_code == 500
    assert response.json() == CLEAN_500


def test_order_save_failure_never_shows_internals(app_data, override):
    add_to_cart(app_data)
    override(get_order_repository, FailingOrderRepository())
    text = checkout(app_data).text
    assert "Traceback" not in text and "disk full" not in text and "/secret/path" not in text


def test_order_save_failure_leaves_the_cart_unchanged_and_lists_no_order(app_data, override):
    add_to_cart(app_data)
    cart_before = my_cart(app_data)
    override(get_order_repository, FailingOrderRepository())
    assert checkout(app_data).status_code == 500
    app.dependency_overrides.pop(get_order_repository)  # storage works again

    assert my_cart(app_data) == cart_before
    assert my_cart(app_data)["status"] == "active" and my_cart(app_data)["items"]
    assert my_orders(app_data) == []


def test_customer_can_check_out_again_once_storage_works(app_data, override):
    add_to_cart(app_data)
    override(get_order_repository, FailingOrderRepository())
    assert checkout(app_data).status_code == 500
    app.dependency_overrides.pop(get_order_repository)

    retry = checkout(app_data)
    assert retry.status_code == 201 and retry.json()["status"] == "placed"
    assert len(my_orders(app_data)) == 1


def test_real_unwritable_order_file_is_also_a_clean_500(app_data):
    add_to_cart(app_data)
    orders_file = app_data.data_dir / "orders.json"
    orders_file.unlink()
    orders_file.mkdir()  # a folder where the file should be: reading and writing both fail
    cart_before = my_cart(app_data)
    response = checkout(app_data)
    assert response.status_code == 500 and response.json() == CLEAN_500
    assert my_cart(app_data) == cart_before


# ---- the order is saved but the cart cannot be closed: through the API ----


def test_cart_close_failure_still_returns_201_and_the_placed_order(app_data, override):
    add_to_cart(app_data)
    override(
        get_cart_repository,
        CartRepositoryThatCannotClose(CartRepository(app_data.data_dir / "carts.json")),
    )
    response = checkout(app_data)
    assert response.status_code == 201
    assert response.json()["status"] == "placed" and response.json()["customer_id"] == 4
    assert response.headers["x-cart-warning"] == "not-closed"


def test_order_is_listed_even_though_the_cart_was_not_closed(app_data, override):
    add_to_cart(app_data)
    override(
        get_cart_repository,
        CartRepositoryThatCannotClose(CartRepository(app_data.data_dir / "carts.json")),
    )
    placed = checkout(app_data).json()
    app.dependency_overrides.pop(get_cart_repository)

    orders = my_orders(app_data)
    assert [o["id"] for o in orders] == [placed["id"]]
    assert orders[0]["status"] == "placed"
    assert my_cart(app_data)["status"] == "active"  # the cart is still open


def test_normal_checkout_has_no_cart_warning(app_data):
    add_to_cart(app_data)
    response = checkout(app_data)
    assert response.status_code == 201
    assert "x-cart-warning" not in response.headers


def test_checkout_documents_the_cart_warning_header_and_500():
    responses = app.openapi()["paths"]["/checkout"]["post"]["responses"]
    assert "X-Cart-Warning" in responses["201"]["headers"]
    assert "500" in responses and "schema" in responses["201"]["content"]["application/json"]


# ---- the same two cases without HTTP ----


def test_place_order_reports_the_cart_closed_on_success(env):
    fill_cart(env, (1, 2))
    result = env["checkout"].place_order(env["alice"])
    assert result.cart_closed is True
    assert env["orders"].get_by_id(result.order.id) == result.order


def test_place_order_when_the_cart_cannot_be_closed_still_places_the_order(env, monkeypatch):
    fill_cart(env, (1, 2))

    def cannot_close(cart):
        raise DataAccessError("disk full")

    monkeypatch.setattr(env["cart_service"], "mark_checked_out", cannot_close)
    result = env["checkout"].place_order(env["alice"])

    assert result.cart_closed is False
    assert result.order.status.value == "placed"
    assert env["orders"].get_by_id(result.order.id) == result.order  # it was really saved
    cart = env["carts"].get_active_for_customer(4)
    assert cart is not None and cart.status == CartStatus.active


def test_checkout_still_returns_just_the_order(env):
    fill_cart(env, (1, 1))
    order = env["checkout"].checkout(env["alice"])
    assert order.id == 1 and order.status.value == "placed"


def test_order_save_failure_still_raises_from_place_order(env):
    from test_checkout_service import FailingOrderRepository as ServiceFailing

    fill_cart(env, (1, 1))
    with pytest.raises(DataAccessError):
        env["make_service"](ServiceFailing()).place_order(env["alice"])
    assert env["orders"].list_all() == []
