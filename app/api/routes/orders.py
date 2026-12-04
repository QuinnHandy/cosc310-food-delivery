from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.dependencies import get_order_service, require_restaurant_access, require_role
from app.api.openapi import NOT_ALLOWED, NOT_SIGNED_IN, RESTAURANT_NOT_FOUND, RestaurantId, data_error
from app.schemas.common import ErrorResponse
from app.schemas.order import Order, OrderStatus, OrderStatusUpdate
from app.schemas.user import User
from app.services.order_service import OrderService

router = APIRouter(tags=["orders"])

CustomerId = Annotated[int, Path(description="ID of the customer.")]
OrderId = Annotated[int, Path(description="ID of the order.")]

CUSTOMER_NOT_FOUND = {
    404: {
        "model": ErrorResponse,
        "description": "No customer has this ID (owner and admin IDs count as not found).",
        "content": {"application/json": {"example": {"detail": "Customer 99 not found", "code": "not_found",}}},
    }
}
ORDER_NOT_FOUND = {
    404: {
        "model": ErrorResponse,
        "description": "No order has this ID.",
        "content": {"application/json": {"example": {"detail": "Order 99 not found", "code": "not_found",}}},
    }
}

ORDER_NOT_YOURS = {
    403: {
        "model": ErrorResponse,
        "description": (
            "The account is deactivated, or the order belongs to another customer "
            "or another restaurant."
        ),
        "content": {
            "application/json": {
                "example": {
                    "detail": "You do not have permission to view this order",
                    "code": "forbidden",
                }
            }
        },
    }
}

ORDER_STATUS_CONFLICT = {
    409: {
        "model": ErrorResponse,
        "description": "The order cannot move to that status from its current one (a step was skipped, it would go backwards, the order is already delivered or cancelled, or the status is not one this endpoint sets).",
        "content": {
            "application/json": {
                "example": {
                    "detail": "Cannot change order 1 from 'placed' to 'preparing'",
                    "code": "conflict",
                }
            }
        },
    }
}

DATA_ERROR = data_error("Stored order or user data could not be read.")


# "/customers/me/orders" must stay above "/customers/{customer_id}/orders", or "me" would be
# read as a customer ID and answered with 422.
@router.get(
    "/customers/me/orders",
    response_model=list[Order],
    summary="List my orders",
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **DATA_ERROR},
)
def list_my_orders(
    user: User = Depends(require_role("customer")),
    service: OrderService = Depends(get_order_service),
) -> list[Order]:
    """Returns the signed-in customer's orders, newest first. Requires a `customer` token.

    Only the caller's own orders are returned. A customer with no orders gets `200` with an empty list `[]`, not a `404`. Each order keeps the item names and prices from checkout.

    Returns `401` without a valid token and `403` for other roles or a deactivated account.
    """
    return service.list_my_orders(user)


@router.get(
    "/customers/{customer_id}/orders",
    response_model=list[Order],
    summary="List a customer's orders (admin)",
    dependencies=[Depends(require_role("admin"))],
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **CUSTOMER_NOT_FOUND, **DATA_ERROR},
)
def list_customer_orders(
    customer_id: CustomerId,
    service: OrderService = Depends(get_order_service),
) -> list[Order]:
    """Returns any customer's orders, newest first. Requires an `admin` token.

    An existing customer with no orders gets `200` with an empty list `[]`.

    Returns `401` without a valid token, `403` for any other role, `404` if no customer has this ID, and `422` if the ID is not an integer.
    """
    return service.list_orders_for_customer(customer_id)


@router.get(
    "/orders/{order_id}",
    response_model=Order,
    summary="View one order",
    responses={**NOT_SIGNED_IN, **ORDER_NOT_YOURS, **ORDER_NOT_FOUND, **DATA_ERROR},
)
def get_order(
    order_id: OrderId,
    user: User = Depends(require_role("customer", "admin", "restaurant_owner")),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Returns one order with the item names, prices and totals saved at checkout. A `customer` token sees only their own orders; a `restaurant_owner` token sees orders placed at their own restaurant; an `admin` token sees any order.

    Returns `401` without a valid token, `403` for a deactivated account, a customer asking for another customer's order, or an owner asking for another restaurant's order, `404` if no order has this ID, and `422` if the ID is not an integer.
    """
    return service.get_order(user, order_id)


@router.get(
    "/restaurants/{restaurant_id}/orders",
    response_model=list[Order],
    summary="List a restaurant's orders",
    dependencies=[Depends(require_restaurant_access)],
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **RESTAURANT_NOT_FOUND, **DATA_ERROR},
)
def list_restaurant_orders(
    restaurant_id: RestaurantId,
    status: Annotated[
        OrderStatus | None,
        Query(description="Only return orders with this status. Leave out for all orders."),
    ] = None,
    service: OrderService = Depends(get_order_service),
) -> list[Order]:
    """Returns the orders placed at this restaurant, newest first. Requires an `admin` or the `restaurant_owner` of this restaurant.

    Add `?status=` to keep only orders with that status. A restaurant with no matching orders gets `200` with an empty list `[]`. Each order keeps the item names and prices from checkout.

    Returns `401` without a valid token, `403` for a customer, another restaurant's owner, or a deactivated account, `404` if no restaurant has this ID (admin only; other callers get `403`), and `422` if the ID is not an integer or the status is unknown.
    """
    return service.list_restaurant_orders(restaurant_id, status)


@router.patch(
    "/orders/{order_id}/status",
    response_model=Order,
    summary="Advance an order's status",
    responses={
        **NOT_SIGNED_IN,
        **NOT_ALLOWED,
        **ORDER_NOT_FOUND,
        **ORDER_STATUS_CONFLICT,
        **DATA_ERROR,
    },
)
def advance_order_status(
    order_id: OrderId,
    body: OrderStatusUpdate,
    user: User = Depends(require_role("restaurant_owner", "admin")),
    service: OrderService = Depends(get_order_service),
) -> Order:
    """Moves an order one step along the kitchen path: `placed` -> `accepted` -> `preparing` -> `ready_for_pickup`. Requires an `admin` or the `restaurant_owner` of the restaurant the order was placed at.

    Send `{"status": "accepted"}` (or `preparing`, `ready_for_pickup`). The change is saved with the time and the user who made it, added to the order's `status_history`; nothing else on the order changes. Cancelling and the delivery steps (`out_for_delivery`, `delivered`) are not made here.

    Returns `401` without a valid token, `403` for a customer, a deactivated account, or an owner changing another restaurant's order, `404` if no order has this ID, `409` if the status is not the next step from the order's current status (including any change to a `delivered` or `cancelled` order, and `placed`, `cancelled`, `out_for_delivery` or `delivered` as the new status), and `422` if the ID is not an integer, the body has other fields, or the status is not a known order status.
    """
    return service.advance_status(user, order_id, body.status)
