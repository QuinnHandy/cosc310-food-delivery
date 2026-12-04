"""Order models (#93).

An order is a record of what was bought, so it stores a *snapshot*: each line keeps the item's
name and the unit price at the moment of checkout, plus the totals the customer was charged.
Editing or deactivating a menu item later never changes an order that already exists.
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OrderStatus(str, Enum):
    """Where the order is (#146).

    The normal path is placed -> accepted -> preparing -> ready_for_pickup ->
    out_for_delivery -> delivered. An order can be cancelled while it is placed or accepted.
    delivered and cancelled are final. Which changes are allowed, and by whom, is defined once
    in STATUS_TRANSITIONS in app/services/order_service.py.
    """

    placed = "placed"
    accepted = "accepted"
    preparing = "preparing"
    ready_for_pickup = "ready_for_pickup"
    out_for_delivery = "out_for_delivery"
    delivered = "delivered"
    cancelled = "cancelled"


class OrderLine(BaseModel):
    """One item in an order, as it was at checkout."""

    menu_item_id: int = Field(description="ID of the menu item (kept for reference only).")
    name: str = Field(min_length=1, description="Item name at checkout.")
    unit_price: float = Field(ge=0, description="Price of one item at checkout, in dollars.")
    quantity: int = Field(ge=1, description="How many were ordered.")
    line_total: float = Field(ge=0, description="unit_price x quantity, rounded to cents.")


class OrderDraft(BaseModel):
    """Everything about an order except the ID and time, which the repository assigns.

    Checkout (#94) builds one of these from the cart; it is never sent by a client.
    """

    customer_id: int = Field(description="ID of the customer (user) who placed the order.")
    restaurant_id: int = Field(description="Restaurant every item was ordered from.")
    restaurant_name: str = Field(
        min_length=1, description="Restaurant name at checkout, kept so the order still reads correctly if it is renamed."
    )
    items: list[OrderLine] = Field(min_length=1, description="Lines in the order they were in the cart.")
    subtotal: float = Field(ge=0, description="Sum of the line totals.")
    delivery_fee: float = Field(ge=0, description="Delivery fee charged.")
    total: float = Field(ge=0, description="subtotal + delivery_fee.")
    delivery_address: str = Field(
        default="", description="Customer's delivery address at checkout."
    )


class StatusChange(BaseModel):
    """One entry in an order's status history (#146)."""

    status: OrderStatus = Field(description="The status the order moved to.")
    changed_at: datetime = Field(description="When the change happened (UTC).")
    changed_by: int = Field(description="ID of the user who made the change.")


class Order(OrderDraft):
    """An order as stored in data/orders.json.

    Only status and status_history ever change after checkout; the snapshot stays as it was.
    """

    id: int = Field(description="Server-assigned unique ID. Never changes and is never reused.")
    status: OrderStatus = Field(default=OrderStatus.placed, description="Current order status.")
    created_at: datetime = Field(description="When the order was placed (UTC).")
    status_history: list[StatusChange] = Field(
        default_factory=list,
        description=(
            "Every status the order has had, oldest first, starting with 'placed'. "
            "Empty for orders saved before status history was added."
        ),
    )


# The statuses a restaurant owner or admin can move an order to with PATCH /orders/{id}/status
# (#147). Cancelling is a separate endpoint (#148); out_for_delivery and delivered belong to
# the delivery workflow (#156, #157).
ADVANCE_TARGETS = (OrderStatus.accepted, OrderStatus.preparing, OrderStatus.ready_for_pickup)


class OrderStatusUpdate(BaseModel):
    """Request body for advancing an order to its next kitchen status (#147)."""

    model_config = ConfigDict(extra="forbid")

    status: OrderStatus = Field(
        description=(
            "The status to move the order to: 'accepted', 'preparing' or 'ready_for_pickup'. "
            "It must be the very next step after the order's current status."
        ),
        examples=["accepted"],
    )

    @field_validator("status")
    @classmethod
    def only_advance_targets(cls, value: OrderStatus) -> OrderStatus:
        if value not in ADVANCE_TARGETS:
            allowed = ", ".join(f"'{status.value}'" for status in ADVANCE_TARGETS)
            raise ValueError(f"status must be one of {allowed}")
        return value
