from fastapi import APIRouter, Depends

from app.api.dependencies import get_report_service, require_role
from app.api.openapi import NOT_ALLOWED, NOT_SIGNED_IN, data_error
from app.schemas.report import OrderStatusCounts
from app.services.report_service import ReportService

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
