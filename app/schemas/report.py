"""Response models for the admin reports (#161, #159, #160)."""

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


class RestaurantRevenue(BaseModel):
    """One restaurant's delivered orders, for GET /reports/revenue-by-restaurant (#159)."""

    restaurant_id: int = Field(description="ID of the restaurant, as saved on its orders.", examples=[1])
    restaurant_name: str = Field(
        description=(
            "The restaurant's name from the order snapshot: the name on its most recent delivered "
            "order, so a rename shows up on the next delivered order, not on old ones."
        ),
        examples=["Golden Dragon"],
    )
    order_count: int = Field(ge=1, description="How many delivered orders the restaurant has.", examples=[4])
    revenue: float = Field(
        ge=0,
        description=(
            "The sum of the `subtotal` of its delivered orders, in dollars, rounded to cents. "
            "The delivery fee is not counted."
        ),
        examples=[112.5],
    )


class TopItem(BaseModel):
    """One menu item's total quantity, for GET /reports/top-items (#160)."""

    menu_item_id: int = Field(description="ID of the menu item, as saved on the order lines.", examples=[1])
    name: str = Field(
        description=(
            "The item's name from the order snapshot: the name on its most recent non-cancelled "
            "order, so a rename or deactivation never changes or hides it."
        ),
        examples=["Kung Pao Chicken"],
    )
    restaurant_id: int = Field(description="ID of the restaurant the item was ordered from.", examples=[1])
    restaurant_name: str = Field(
        description="The restaurant's name from the same most recent order's snapshot.",
        examples=["Golden Dragon"],
    )
    total_quantity: int = Field(
        ge=1, description="The quantity ordered across all non-cancelled orders.", examples=[12]
    )
