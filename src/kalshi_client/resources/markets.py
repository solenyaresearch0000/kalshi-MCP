# resources/markets.py
from pydantic import BaseModel, Field
from typing import Optional, List, Literal, TYPE_CHECKING
import httpx

if TYPE_CHECKING:
    from ..base import BaseAPIClient

# ============================================================================
# Schemas
# ============================================================================


class SearchMarketsRequest(BaseModel):
    """Request schema for the GET /trade-api/v2/markets endpoint."""

    event_ticker: Optional[str] = Field(
        default=None, description="Filter by event ticker"
    )
    series_ticker: Optional[str] = Field(
        default=None, description="Filter by series ticker"
    )
    status: Optional[Literal["open", "closed", "settled"]] = Field(
        default=None, description="Market status filter"
    )
    max_close_ts: Optional[int] = Field(
        default=None, description="Markets closing before this Unix timestamp (ms)"
    )
    min_close_ts: Optional[int] = Field(
        default=None, description="Markets closing after this Unix timestamp (ms)"
    )
    tickers: Optional[str] = Field(
        default=None, description="Comma-separated list of market tickers"
    )
    limit: Optional[int] = Field(
        default=100, ge=1, le=1000, description="Results per page (1-1000)"
    )
    cursor: Optional[str] = Field(
        default=None, description="Pagination cursor from previous response"
    )


class GetMarketRequest(BaseModel):
    """Request schema for GET /trade-api/v2/markets/{ticker} endpoint."""

    ticker: str = Field(..., description="Market ticker (required)")


class GetOrderbookRequest(BaseModel):
    """Request schema for GET /trade-api/v2/markets/orderbook endpoint."""

    ticker: str = Field(..., description="Market ticker (required)")
    depth: Optional[int] = Field(
        default=5, ge=1, le=100, description="Number of price levels (1-100)"
    )


class OrderbookLevel(BaseModel):
    """Single orderbook price level."""

    price: int = Field(description="Price in cents (1-99)")
    count: int = Field(description="Number of contracts at this price level")


class OrderbookResponse(BaseModel):
    """Response from GET /trade-api/v2/markets/orderbook endpoint."""

    yes: List[OrderbookLevel] = Field(
        default_factory=list, description="YES side orderbook levels"
    )
    no: List[OrderbookLevel] = Field(
        default_factory=list, description="NO side orderbook levels"
    )

    @property
    def best_yes_bid(self) -> Optional[int]:
        """Get best (highest) YES bid price."""
        if self.yes:
            return max(level.price for level in self.yes)
        return None

    @property
    def best_yes_ask(self) -> Optional[int]:
        """Get best (lowest) YES ask price."""
        # In orderbook, asks are typically sorted by price
        if self.yes:
            return min(level.price for level in self.yes)
        return None


# ============================================================================
# Domain Models
# ============================================================================


class Market(BaseModel):
    """Market domain model."""

    ticker: str = Field(description="Unique market identifier")
    event_ticker: str = Field(description="Parent event identifier")
    series_ticker: str = Field(description="Parent series identifier")
    title: str = Field(description="Market question/title")
    subtitle: Optional[str] = Field(default=None, description="Additional context")
    yes_price: int = Field(description="Current YES price in cents (0-100)")
    no_price: int = Field(description="Current NO price in cents (0-100)")
    volume: int = Field(description="Total trading volume")
    open_interest: int = Field(description="Total open contracts")
    close_time: int = Field(description="Market close time (Unix timestamp ms)")
    status: str = Field(description="Market status (open, closed, settled)")
    yes_ask: Optional[int] = Field(
        default=None, description="Best YES ask price in cents"
    )
    yes_bid: Optional[int] = Field(
        default=None, description="Best YES bid price in cents"
    )
    no_ask: Optional[int] = Field(
        default=None, description="Best NO ask price in cents"
    )
    no_bid: Optional[int] = Field(
        default=None, description="Best NO bid price in cents"
    )

    @property
    def yes_price_decimal(self) -> float:
        """YES price as decimal (0.52 not 52)."""
        return self.yes_price / 100.0

    @property
    def no_price_decimal(self) -> float:
        """NO price as decimal."""
        return self.no_price / 100.0

    @property
    def spread(self) -> Optional[int]:
        """Bid-ask spread in cents."""
        if self.yes_ask is not None and self.yes_bid is not None:
            return self.yes_ask - self.yes_bid
        return None

    @property
    def is_open(self) -> bool:
        """Check if market is open for trading."""
        return self.status == "open"

    @property
    def is_settled(self) -> bool:
        """Check if market has been settled."""
        return self.status == "settled"


class SearchMarketsResponse(BaseModel):
    """Response from GET /trade-api/v2/markets endpoint."""

    markets: List[Market] = Field(
        default_factory=list, description="List of markets matching query"
    )
    cursor: Optional[str] = Field(
        default=None, description="Pagination cursor for next page"
    )

    @property
    def open_markets_count(self) -> int:
        """Count of open markets in response."""
        return sum(1 for m in self.markets if m.is_open)


# ============================================================================
# Resource
# ============================================================================


class MarketResource:
    """Market-related endpoints."""

    def __init__(self, client: "BaseAPIClient"):
        self._client = client

    async def search(
        self, params: Optional[SearchMarketsRequest] = None
    ) -> SearchMarketsResponse:
        """Search and filter Kalshi markets.

        This endpoint allows searching for markets with various filters including
        event ticker, series ticker, status, and time ranges.

        Args:
            params: Optional search parameters and filters

        Returns:
            List of markets matching search criteria with pagination cursor

        Raises:
            ValueError: On invalid search parameters
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = SearchMarketsRequest(status="open", limit=50)
            ...     response = await client.markets.search(params)
            ...     for market in response.markets:
            ...         print(f"{market.ticker}: {market.yes_price}¢")
        """
        try:
            query_params = params.model_dump(exclude_none=True) if params else {}

            response = await self._client._client.get(
                "/trade-api/v2/markets", params=query_params
            )
            response.raise_for_status()

            return SearchMarketsResponse(**response.json())

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 400:
                try:
                    detail = e.response.json().get("detail", "Invalid search parameters")
                except:
                    detail = "Invalid search parameters"
                raise ValueError(f"Bad request: {detail}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(f"HTTP {e.response.status_code} error: {e}") from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e

    async def get(self, params: GetMarketRequest) -> Market:
        """Get detailed information about a specific market.

        Args:
            params: Market ticker to retrieve

        Returns:
            Full market details including prices, volume, and status

        Raises:
            ValueError: Market not found or invalid ticker
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = GetMarketRequest(ticker="PRES-2025-WINNER-DEM")
            ...     market = await client.markets.get(params)
            ...     print(f"Current price: {market.yes_price_decimal:.2f}")
        """
        try:
            response = await self._client._client.get(
                f"/trade-api/v2/markets/{params.ticker}"
            )
            response.raise_for_status()

            # API returns market object directly
            market_data = response.json()
            return Market(**market_data)

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(f"Market '{params.ticker}' not found") from e
            elif e.response.status_code == 400:
                raise ValueError(f"Invalid market ticker: {params.ticker}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(f"HTTP {e.response.status_code} error: {e}") from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e

    async def orderbook(self, params: GetOrderbookRequest) -> OrderbookResponse:
        """Get current orderbook (bid/ask spreads) for a market.

        Args:
            params: Market ticker and optional depth

        Returns:
            Orderbook with YES and NO side price levels

        Raises:
            ValueError: Market not found or invalid parameters
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = GetOrderbookRequest(ticker="PRES-2025-WINNER-DEM", depth=10)
            ...     book = await client.markets.orderbook(params)
            ...     print(f"Best YES bid: {book.best_yes_bid}¢")
        """
        try:
            query_params = params.model_dump(exclude_none=True)

            response = await self._client._client.get(
                "/trade-api/v2/markets/orderbook", params=query_params
            )
            response.raise_for_status()

            return OrderbookResponse(**response.json())

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(f"Market '{params.ticker}' not found") from e
            elif e.response.status_code == 400:
                try:
                    detail = e.response.json().get("detail", "Invalid parameters")
                except:
                    detail = "Invalid parameters"
                raise ValueError(f"Bad request: {detail}") from e
            elif e.response.status_code == 401:
                raise RuntimeError("Authentication failed. Check API credentials.") from e
            elif e.response.status_code == 429:
                raise RuntimeError("Rate limited. Please retry after a delay.") from e
            else:
                raise RuntimeError(f"HTTP {e.response.status_code} error: {e}") from e

        except httpx.RequestError as e:
            raise RuntimeError(f"Network error: {str(e)}") from e

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {str(e)}") from e
