# resources/orders.py
from pydantic import BaseModel, Field, model_validator
from typing import Optional, List, TYPE_CHECKING
import httpx

if TYPE_CHECKING:
    from ..base import BaseAPIClient
    from ..schemas import CreateOrderRequest

# ============================================================================
# Schemas
# ============================================================================


class CancelOrderRequest(BaseModel):
    """Request schema for DELETE /trade-api/v2/portfolio/orders/{order_id} endpoint."""

    order_id: str = Field(..., description="Kalshi order UUID (required)")


class Order(BaseModel):
    """Order domain model."""

    order_id: str = Field(description="Unique order identifier")
    ticker: str = Field(description="Market ticker")
    status: str = Field(description="Order status (open, filled, cancelled, etc.)")
    side: str = Field(description="YES or NO")
    action: str = Field(description="buy or sell")
    type: str = Field(description="market or limit")
    count: int = Field(description="Number of contracts")
    yes_price: Optional[int] = Field(default=None, description="YES price in cents")
    no_price: Optional[int] = Field(default=None, description="NO price in cents")

    @property
    def is_filled(self) -> bool:
        """Check if order is completely filled."""
        return self.status == "filled"

    @property
    def is_open(self) -> bool:
        """Check if order is still open."""
        return self.status == "open"

    @property
    def is_cancelled(self) -> bool:
        """Check if order was cancelled."""
        return self.status == "cancelled"


class CancelOrderResponse(BaseModel):
    """Response from DELETE /trade-api/v2/portfolio/orders/{order_id} endpoint."""

    order: Order = Field(description="Cancelled order details")


class AmendOrderRequest(BaseModel):
    """Request schema for POST /trade-api/v2/portfolio/orders/amend endpoint."""

    order_id: str = Field(..., description="Order UUID to amend (required)")
    new_count: Optional[int] = Field(
        default=None, gt=0, description="New contract count"
    )
    new_yes_price: Optional[int] = Field(
        default=None, ge=1, le=99, description="New YES price in cents (1-99)"
    )
    new_no_price: Optional[int] = Field(
        default=None, ge=1, le=99, description="New NO price in cents (1-99)"
    )

    @model_validator(mode='after')
    def check_at_least_one_param(self):
        """Validate at least one amendment parameter provided."""
        if not any([self.new_count, self.new_yes_price, self.new_no_price]):
            raise ValueError(
                "Must provide at least one of: new_count, new_yes_price, new_no_price"
            )
        return self


class BatchOrdersRequest(BaseModel):
    """Request schema for POST /trade-api/v2/portfolio/orders/batch endpoint."""

    orders: List[dict] = Field(
        ..., max_length=20, description="Up to 20 orders (CreateOrderRequest dicts)"
    )


class BatchOrdersResponse(BaseModel):
    """Response from POST /trade-api/v2/portfolio/orders/batch endpoint."""

    orders: List[Order] = Field(
        default_factory=list, description="List of created orders"
    )


# ============================================================================
# Resource
# ============================================================================


class OrderResource:
    """Order management endpoints."""

    def __init__(self, client: "BaseAPIClient"):
        self._client = client

    async def cancel(self, params: CancelOrderRequest) -> CancelOrderResponse:
        """Cancel an existing order by ID.

        Args:
            params: Order ID to cancel

        Returns:
            Cancelled order confirmation

        Raises:
            ValueError: Order not found or already filled/cancelled
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = CancelOrderRequest(order_id="abc-123-xyz")
            ...     response = await client.orders.cancel(params)
            ...     print(f"Cancelled order status: {response.order.status}")
        """
        try:
            response = await self._client._client.delete(
                f"/trade-api/v2/portfolio/orders/{params.order_id}"
            )
            response.raise_for_status()
            return CancelOrderResponse(**response.json())

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(
                    f"Order {params.order_id} not found. It may have already been filled or cancelled."
                ) from e
            elif e.response.status_code == 400:
                try:
                    detail = e.response.json().get("detail", "Cannot cancel order")
                except:
                    detail = "Cannot cancel order"
                raise ValueError(f"Cannot cancel order: {detail}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(
                    f"HTTP {e.response.status_code} error: {e}"
                ) from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e

    async def amend(self, params: AmendOrderRequest) -> Order:
        """Amend an existing order's price or quantity (atomic cancel + create).

        This operation is atomic - it cancels the original order and creates a new one.
        If the amendment fails, the original order remains.

        Args:
            params: Order ID and new parameters (at least one required)

        Returns:
            New order object (original was cancelled)

        Raises:
            ValueError: Invalid parameters or order not found
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = AmendOrderRequest(
            ...         order_id="abc-123-xyz",
            ...         new_yes_price=55,
            ...         new_count=20
            ...     )
            ...     new_order = await client.orders.amend(params)
            ...     print(f"Amended to new order: {new_order.order_id}")
        """
        try:
            body = params.model_dump(exclude_none=True)
            response = await self._client._client.post(
                "/trade-api/v2/portfolio/orders/amend", json=body
            )
            response.raise_for_status()

            # API returns order object directly
            order_data = response.json()
            return Order(**order_data)

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(f"Order {params.order_id} not found") from e
            elif e.response.status_code == 400:
                try:
                    detail = e.response.json().get("detail", "Invalid amendment parameters")
                except:
                    detail = "Invalid amendment parameters"
                raise ValueError(f"Cannot amend order: {detail}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(
                    f"HTTP {e.response.status_code} error: {e}"
                ) from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e

    async def batch(self, params: BatchOrdersRequest) -> BatchOrdersResponse:
        """Submit multiple orders atomically (all succeed or all fail).

        Args:
            params: List of orders to create (max 20)

        Returns:
            List of created order objects

        Raises:
            ValueError: Invalid order parameters
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = BatchOrdersRequest(orders=[
            ...         {"action": "buy", "ticker": "MARKET-1", "side": "yes", ...},
            ...         {"action": "buy", "ticker": "MARKET-2", "side": "no", ...}
            ...     ])
            ...     response = await client.orders.batch(params)
            ...     print(f"Created {len(response.orders)} orders")
        """
        try:
            body = {"orders": params.orders}
            response = await self._client._client.post(
                "/trade-api/v2/portfolio/orders/batch", json=body
            )
            response.raise_for_status()
            return BatchOrdersResponse(**response.json())

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 400:
                try:
                    detail = e.response.json().get("detail", "Invalid batch order parameters")
                except:
                    detail = "Invalid batch order parameters"
                raise ValueError(f"Batch order failed: {detail}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(
                    f"HTTP {e.response.status_code} error: {e}"
                ) from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e
