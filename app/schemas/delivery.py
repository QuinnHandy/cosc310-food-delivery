
"""Delivery models (#152).

Stores delivery information separately from orders and users.
Business rules and authorization are handled by the service layer.
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DeliveryStatus(str, Enum):
    """Possible stages of a delivery."""

    created = "created"
    assigned = "assigned"
    picked_up = "picked_up"
    delivered = "delivered"
    cancelled = "cancelled"


class Delivery(BaseModel):
    """A delivery as stored in data/deliveries.json."""

    id: int = Field(
        ge=1,
        description="Server-assigned unique delivery ID.",
    )

    order_id: int = Field(
        ge=1,
        description="ID of the order associated with this delivery.",
    )

    driver_id: int | None = Field(
        default=None,
        ge=1,
        description="Assigned driver ID. Null until assigned.",
    )

    status: DeliveryStatus = Field(
        default=DeliveryStatus.created,
        description="Current delivery status.",
    )

    delivery_address: str = Field(
        min_length=1,
        description="Delivery address copied from the order snapshot.",
    )

    created_at: datetime = Field(
        description="When the delivery was created (UTC).",
    )

    updated_at: datetime = Field(
        description="When the delivery was last updated (UTC).",
    )
