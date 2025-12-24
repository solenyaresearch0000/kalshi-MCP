# resources/events.py
from pydantic import BaseModel, Field
from typing import Optional, List, TYPE_CHECKING
import httpx

if TYPE_CHECKING:
    from ..base import BaseAPIClient

# ============================================================================
# Schemas
# ============================================================================


class SearchEventsRequest(BaseModel):
    """Request schema for the GET /trade-api/v2/events endpoint."""

    series_ticker: Optional[str] = Field(
        default=None, description="Filter by series ticker"
    )
    status: Optional[str] = Field(default=None, description="Event status filter")
    with_nested_markets: Optional[bool] = Field(
        default=None, description="Include market data in response"
    )
    limit: Optional[int] = Field(
        default=100, ge=1, le=1000, description="Results per page (1-1000)"
    )
    cursor: Optional[str] = Field(
        default=None, description="Pagination cursor from previous response"
    )


class GetEventRequest(BaseModel):
    """Request schema for GET /trade-api/v2/events/{event_ticker} endpoint."""

    event_ticker: str = Field(..., description="Event ticker (required)")


class GetSeriesRequest(BaseModel):
    """Request schema for GET /trade-api/v2/series/{series_ticker} endpoint."""

    series_ticker: str = Field(..., description="Series ticker (required)")


# ============================================================================
# Domain Models
# ============================================================================


class Event(BaseModel):
    """Event domain model."""

    event_ticker: str = Field(description="Unique event identifier")
    series_ticker: str = Field(description="Parent series identifier")
    title: str = Field(description="Event title")
    category: Optional[str] = Field(default=None, description="Event category")
    sub_title: Optional[str] = Field(default=None, description="Event subtitle")
    status: str = Field(description="Event status")
    mutually_exclusive: bool = Field(
        default=False, description="Whether event markets are mutually exclusive"
    )

    @property
    def is_active(self) -> bool:
        """Check if event is active."""
        return self.status == "active"


class Series(BaseModel):
    """Series domain model."""

    series_ticker: str = Field(description="Unique series identifier")
    title: str = Field(description="Series title")
    category: str = Field(description="Series category")
    frequency: Optional[str] = Field(
        default=None, description="Event frequency (one-time, daily, weekly, etc.)"
    )
    tags: List[str] = Field(default_factory=list, description="Series tags")


class SearchEventsResponse(BaseModel):
    """Response from GET /trade-api/v2/events endpoint."""

    events: List[Event] = Field(
        default_factory=list, description="List of events matching query"
    )
    cursor: Optional[str] = Field(
        default=None, description="Pagination cursor for next page"
    )


# ============================================================================
# Resource
# ============================================================================


class EventResource:
    """Event-related endpoints."""

    def __init__(self, client: "BaseAPIClient"):
        self._client = client

    async def search(
        self, params: Optional[SearchEventsRequest] = None
    ) -> SearchEventsResponse:
        """Search for events (collections of related markets).

        Args:
            params: Optional search parameters and filters

        Returns:
            List of events matching search criteria with pagination cursor

        Raises:
            ValueError: On invalid search parameters
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = SearchEventsRequest(series_ticker="PRES", limit=20)
            ...     response = await client.events.search(params)
            ...     for event in response.events:
            ...         print(f"{event.event_ticker}: {event.title}")
        """
        try:
            query_params = params.model_dump(exclude_none=True) if params else {}

            response = await self._client._client.get(
                "/trade-api/v2/events", params=query_params
            )
            response.raise_for_status()

            return SearchEventsResponse(**response.json())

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

    async def get(self, params: GetEventRequest) -> Event:
        """Get detailed information about a specific event.

        Args:
            params: Event ticker to retrieve

        Returns:
            Full event details including title, status, and metadata

        Raises:
            ValueError: Event not found or invalid ticker
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = GetEventRequest(event_ticker="PRES-2025")
            ...     event = await client.events.get(params)
            ...     print(f"Event: {event.title}")
        """
        try:
            response = await self._client._client.get(
                f"/trade-api/v2/events/{params.event_ticker}"
            )
            response.raise_for_status()

            # API returns event object directly
            event_data = response.json()
            return Event(**event_data)

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(f"Event '{params.event_ticker}' not found") from e
            elif e.response.status_code == 400:
                raise ValueError(f"Invalid event ticker: {params.event_ticker}") from e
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

    async def get_series(self, params: GetSeriesRequest) -> Series:
        """Get information about a market series (category/topic).

        Args:
            params: Series ticker to retrieve

        Returns:
            Series metadata including title, category, frequency

        Raises:
            ValueError: Series not found or invalid ticker
            RuntimeError: On API or network errors

        Example:
            >>> async with client:
            ...     params = GetSeriesRequest(series_ticker="POLITICS")
            ...     series = await client.events.get_series(params)
            ...     print(f"Series: {series.title}")
        """
        try:
            response = await self._client._client.get(
                f"/trade-api/v2/series/{params.series_ticker}"
            )
            response.raise_for_status()

            # API returns series object directly
            series_data = response.json()
            return Series(**series_data)

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ValueError(f"Series '{params.series_ticker}' not found") from e
            elif e.response.status_code == 400:
                raise ValueError(f"Invalid series ticker: {params.series_ticker}") from e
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
