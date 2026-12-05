"""Response models for the admin reports (#161)."""

from pydantic import BaseModel, Field

from app.schemas.order import OrderStatus


class OrderStatusCounts(BaseModel):
    """How many orders are in each status, for GET /reports/order-status-counts (#161)."""

    counts: dict[OrderStatus, int] = Field(
        description=(
            "The number of orders in each status. Every status is always listed, with 0 when "
            "no order has it, in the order an order moves through them."
        ),
        examples=[
            {
                "placed": 2,
                "accepted": 1,
                "preparing": 0,
                "ready_for_pickup": 0,
                "out_for_delivery": 1,
                "delivered": 5,
                "cancelled": 1,
            }
        ],
    )
    total: int = Field(
        ge=0,
        description="The number of orders in orders.json. Always equals the sum of `counts`.",
        examples=[10],
    )
