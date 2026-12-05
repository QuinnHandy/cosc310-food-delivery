"""Delivery endpoints (#153-#157). The rules live in DeliveryService."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path

from app.api.dependencies import get_delivery_service, require_role
from app.api.openapi import NOT_ALLOWED, NOT_SIGNED_IN, data_error
from app.schemas.common import ErrorResponse
from app.schemas.delivery import Delivery, DeliveryStatusUpdate, DriverAssignment
from app.schemas.user import User
from app.services.delivery_service import DeliveryService

router = APIRouter(tags=["deliveries"])

DeliveryId = Annotated[int, Path(description="ID of the delivery.")]
OrderId = Annotated[int, Path(description="ID of the order.")]


def _error(status: int, description: str, detail: str, code: str) -> dict:
    return {
        status: {
            "model": ErrorResponse,
            "description": description,
            "content": {"application/json": {"example": {"detail": detail, "code": code}}},
        }
    }


DATA_ERROR = data_error("Stored delivery, order or user data could not be read or saved.")

ORDER_NOT_FOUND = _error(404, "No order has this ID.", "Order 99 not found", "not_found")
DELIVERY_NOT_FOUND = _error(
    404, "No delivery has this ID.", "Delivery 99 not found", "not_found"
)
ORDER_OR_DELIVERY_NOT_FOUND = _error(
    404,
    "No order has this ID, or the order has never had a delivery.",
    "Order 5 has no delivery",
    "not_found",
)

MANAGE_FORBIDDEN = _error(
    403,
    "The account is deactivated, the role may not do this, or the order belongs to another "
    "restaurant. Checked before the status, so a 403 never reveals it.",
    "Only an admin or the restaurant's owner can manage this delivery",
    "forbidden",
)
VIEW_FORBIDDEN = _error(
    403,
    "The account is deactivated, or the caller is not the order's customer, the restaurant's "
    "owner, the assigned driver or an admin.",
    "You do not have permission to view this delivery",
    "forbidden",
)
PROGRESS_FORBIDDEN = _error(
    403,
    "The account is deactivated, or the caller is not the assigned driver or an admin. "
    "Checked before the status, so a 403 never reveals it.",
    "Only the assigned driver or an admin can update this delivery",
    "forbidden",
)

CREATE_CONFLICT = _error(
    409,
    "The order is not `ready_for_pickup`, or it already has an active delivery. Nothing is saved.",
    "Order 5 is 'preparing', not 'ready_for_pickup'",
    "conflict",
)
ASSIGN_CONFLICT = _error(
    409,
    "The delivery is already picked up, delivered or cancelled. Nothing is saved.",
    "Delivery 3 is 'picked_up' and can no longer be assigned",
    "conflict",
)
PROGRESS_CONFLICT = _error(
    409,
    "The step is not allowed from the delivery's current status (only assigned -> picked_up "
    "and picked_up -> delivered are). The message names both statuses. Nothing is saved.",
    "Cannot change delivery 3 from 'created' to 'delivered'",
    "conflict",
)
NO_ADDRESS = _error(
    422,
    "The order has no delivery address, or the path ID is not an integer.",
    "Order 5 has no delivery address",
    "business_rule",
)
NOT_A_DRIVER = _error(
    422,
    "The `driver_id` is not an active driver (unknown user, another role, or deactivated), "
    "or the body is invalid.",
    "User 4 is not an active driver",
    "business_rule",
)


@router.post(
    "/orders/{order_id}/delivery",
    response_model=Delivery,
    status_code=201,
    summary="Create a delivery for a ready order",
    responses={
        **NOT_SIGNED_IN,
        **MANAGE_FORBIDDEN,
        **ORDER_NOT_FOUND,
        **CREATE_CONFLICT,
        **NO_ADDRESS,
        **DATA_ERROR,
    },
)
def create_delivery(
    order_id: OrderId,
    user: User = Depends(require_role("restaurant_owner", "admin")),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Creates an unassigned delivery (status `created`) for an order that is `ready_for_pickup`. Requires an `admin` token or the `restaurant_owner` of the order's restaurant. No body.

    The delivery address is copied from the order snapshot, not from the customer's current profile.

    Returns `401` without a valid token, `403` for other roles or another restaurant's order, `404` if no order has this ID, `409` if the order is not `ready_for_pickup` or already has an active delivery, and `422` if the order has no address.
    """
    return service.create_for_order(user, order_id)


@router.get(
    "/orders/{order_id}/delivery",
    response_model=Delivery,
    summary="View the delivery for an order",
    responses={**NOT_SIGNED_IN, **VIEW_FORBIDDEN, **ORDER_OR_DELIVERY_NOT_FOUND, **DATA_ERROR},
)
def get_order_delivery(
    order_id: OrderId,
    user: User = Depends(require_role("customer", "restaurant_owner", "driver", "admin")),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Returns the order's newest delivery: the active one, or the last finished one. Allowed for the order's customer, the restaurant's owner, the assigned driver and admins.

    Returns `401` without a valid token, `403` for anyone else, `404` if no order has this ID or the order has no delivery, and `422` if the ID is not an integer.
    """
    return service.get_for_order(user, order_id)


# "/deliveries/me" must stay above "/deliveries/{delivery_id}", or "me" would be read as an ID.
@router.get(
    "/deliveries/me",
    response_model=list[Delivery],
    summary="List my deliveries (driver)",
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **DATA_ERROR},
)
def list_my_deliveries(
    user: User = Depends(require_role("driver")),
    service: DeliveryService = Depends(get_delivery_service),
) -> list[Delivery]:
    """Returns every delivery assigned to the signed-in driver, newest first, including finished ones. Requires a `driver` token.

    A driver with no deliveries gets `200` with an empty list `[]`. Returns `401` without a valid token and `403` for other roles or a deactivated account.
    """
    return service.list_mine(user)


@router.get(
    "/deliveries/{delivery_id}",
    response_model=Delivery,
    summary="View a delivery",
    responses={**NOT_SIGNED_IN, **VIEW_FORBIDDEN, **DELIVERY_NOT_FOUND, **DATA_ERROR},
)
def get_delivery(
    delivery_id: DeliveryId,
    user: User = Depends(require_role("customer", "restaurant_owner", "driver", "admin")),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Returns one delivery. Allowed for the order's customer, the restaurant's owner, the assigned driver and admins.

    Returns `401` without a valid token, `403` for anyone else, `404` if no delivery has this ID, and `422` if the ID is not an integer.
    """
    return service.get_delivery(user, delivery_id)


@router.patch(
    "/deliveries/{delivery_id}/driver",
    response_model=Delivery,
    summary="Assign a driver to a delivery",
    responses={
        **NOT_SIGNED_IN,
        **MANAGE_FORBIDDEN,
        **DELIVERY_NOT_FOUND,
        **ASSIGN_CONFLICT,
        **NOT_A_DRIVER,
        **DATA_ERROR,
    },
)
def assign_driver(
    delivery_id: DeliveryId,
    body: DriverAssignment = Body(description="The driver to assign."),
    user: User = Depends(require_role("restaurant_owner", "admin")),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Assigns an active driver and sets the status to `assigned`. Requires an `admin` token or the `restaurant_owner` of the order's restaurant. Reassigning an `assigned` delivery replaces the driver.

    Returns `401` without a valid token, `403` for other roles or another restaurant's delivery, `404` if no delivery has this ID, `409` if the delivery is picked up, delivered or cancelled, and `422` if `driver_id` is not an active driver.
    """
    return service.assign_driver(user, delivery_id, body.driver_id)


@router.patch(
    "/deliveries/{delivery_id}/status",
    response_model=Delivery,
    summary="Mark a delivery picked up or delivered",
    responses={
        **NOT_SIGNED_IN,
        **PROGRESS_FORBIDDEN,
        **DELIVERY_NOT_FOUND,
        **PROGRESS_CONFLICT,
        **DATA_ERROR,
    },
)
def update_delivery_status(
    delivery_id: DeliveryId,
    body: DeliveryStatusUpdate = Body(description="The new delivery status."),
    user: User = Depends(require_role("driver", "admin")),
    service: DeliveryService = Depends(get_delivery_service),
) -> Delivery:
    """Moves a delivery from `assigned` to `picked_up` (the order becomes `out_for_delivery`), or from `picked_up` to `delivered` (the order becomes `delivered`). Requires the assigned `driver` or an `admin`.

    The delivery and its order move together; if the order cannot be saved, the delivery is put back as it was. The order's items, prices and address never change.

    Returns `401` without a valid token, `403` for other roles or a driver who is not assigned, `404` if no delivery has this ID, `409` for any other step (for example `created` to `delivered`), and `422` for an unknown status.
    """
    return service.update_status(user, delivery_id, body.status)
