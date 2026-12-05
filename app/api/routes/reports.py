from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_report_service, require_role
from app.api.openapi import NOT_ALLOWED, NOT_SIGNED_IN, data_error
from app.schemas.report import OrderStatusCounts, RestaurantRevenue, TopItem
from app.services.report_service import (
    TOP_ITEMS_DEFAULT_LIMIT,
    TOP_ITEMS_MAX_LIMIT,
    ReportService,
)

router = APIRouter(tags=["reports"])

DATA_ERROR = data_error("Stored order data could not be read.")


@router.get(
    "/reports/order-status-counts",
    response_model=OrderStatusCounts,
    summary="Order counts by status (admin)",
    dependencies=[Depends(require_role("admin"))],
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **DATA_ERROR},
)
def order_status_counts(service: ReportService = Depends(get_report_service)) -> OrderStatusCounts:
    """Returns how many orders are in each status, so an admin can see how many are in progress, delivered or cancelled. Requires an `admin` token.

    Every status is listed (`placed`, `accepted`, `preparing`, `ready_for_pickup`, `out_for_delivery`, `delivered`, `cancelled`), with `0` for a status no order has, and `total` is the number of stored orders. With no orders, every count is `0` and `total` is `0`. Nothing is changed.

    Returns `401` without a valid token and `403` for any role other than `admin` or a deactivated account.
    """
    return service.order_status_counts()


@router.get(
    "/reports/revenue-by-restaurant",
    response_model=list[RestaurantRevenue],
    summary="Revenue by restaurant (admin)",
    dependencies=[Depends(require_role("admin"))],
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **DATA_ERROR},
)
def revenue_by_restaurant(
    service: ReportService = Depends(get_report_service),
) -> list[RestaurantRevenue]:
    """Returns each restaurant's delivered order count and revenue, so an admin can see which restaurants earn the most. Requires an `admin` token.

    Only `delivered` orders count; cancelled and in-progress orders do not. `revenue` is the sum of the order `subtotal` (the food, without the delivery fee), in dollars rounded to cents. `restaurant_name` is the name saved on the restaurant's most recent delivered order.

    The list is sorted by revenue, highest first. Restaurants with the same revenue are sorted by `restaurant_id`, lowest first. With no delivered orders the response is `200` and `[]`. Nothing is changed.

    Returns `401` without a valid token and `403` for any role other than `admin` or a deactivated account.
    """
    return service.revenue_by_restaurant()


@router.get(
    "/reports/top-items",
    response_model=list[TopItem],
    summary="Most-ordered items (admin)",
    dependencies=[Depends(require_role("admin"))],
    responses={**NOT_SIGNED_IN, **NOT_ALLOWED, **DATA_ERROR},
)
def top_items(
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=TOP_ITEMS_MAX_LIMIT,
            description=f"How many items to return, from 1 to {TOP_ITEMS_MAX_LIMIT}. Defaults to {TOP_ITEMS_DEFAULT_LIMIT}.",
        ),
    ] = TOP_ITEMS_DEFAULT_LIMIT,
    service: ReportService = Depends(get_report_service),
) -> list[TopItem]:
    """Returns the most-ordered menu items with their total quantity, so an admin can see which dishes are popular. Requires an `admin` token.

    Quantities are counted from every order that is **not cancelled**, including orders still in progress. `name` and the restaurant are the snapshot saved on the item's most recent non-cancelled order, so a renamed or deactivated item still appears under the name it was ordered with.

    The list is sorted by `total_quantity`, highest first. Items with the same quantity are sorted by `menu_item_id`, lowest first. `limit` (1 to 100, default 10) is how many items to return. With no orders the response is `200` and `[]`. Nothing is changed.

    Returns `401` without a valid token, `403` for any role other than `admin` or a deactivated account, and `422` for a `limit` that is not a whole number from 1 to 100.
    """
    return service.top_items(limit)
