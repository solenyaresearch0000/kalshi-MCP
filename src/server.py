import mcp.server.stdio
import mcp.types as types
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from .kalshi_client import KalshiAPIClient
from .schema import (
    GetPositionsRequest,
    GetOrdersRequest,
    GetFillsRequest,
    GetBalanceRequest,
    GetSettlementsRequest,
    CreateOrderRequest,
    GetEventRequest,
)
from .kalshi_client.resources.markets import (
    SearchMarketsRequest,
    GetMarketRequest,
    GetOrderbookRequest,
)
from .kalshi_client.resources.events import (
    SearchEventsRequest,
    GetEventRequest as GetEventRequestNew,
    GetSeriesRequest,
)
from .kalshi_client.resources.orders import (
    CancelOrderRequest,
    AmendOrderRequest,
    BatchOrdersRequest,
)
from .config import settings
from functools import wraps
from typing import Type, Callable, Any


KALSHI_BACKGROUND_INFO = """
Kalshi is a prediction market trading platform.

Some key definitions you need to know:
Event: A specific thing that can be bet on
Market: A collection of events.
For example:
"Chicago high temperature" could be a market
and "Chicago high temperature on April 5th 2025" could be an event
"""


# Create a server instance
server = Server("kalshi-server")
kalshi_client = KalshiAPIClient(
    base_url=settings.BASE_URL,
    private_key_path=settings.KALSHI_PRIVATE_KEY_PATH,
    api_key=settings.KALSHI_API_KEY.get_secret_value(),
)


class ToolRegistry:
    _tools: dict[str, tuple[types.Tool, Callable]] = {}

    @classmethod
    def register_tool(cls, name: str, description: str, input_schema: Type[Any]):
        def decorator(handler: Callable):
            @wraps(handler)
            async def wrapped_handler(request: dict) -> list[types.TextContent]:
                try:
                    result = await handler(request)
                    return [types.TextContent(type="text", text=str(result))]
                except Exception as e:
                    raise e

            cls._tools[name] = (
                types.Tool(
                    name=name,
                    description=description,
                    inputSchema=input_schema.model_json_schema(),
                ),
                wrapped_handler,
            )
            return wrapped_handler

        return decorator

    @classmethod
    def get_tools(cls) -> list[types.Tool]:
        return [tool for tool, _ in cls._tools.values()]

    @classmethod
    def get_handler(cls, name: str) -> Callable:
        if name not in cls._tools:
            raise ValueError(f"Unknown tool: {name}")
        return cls._tools[name][1]


@ToolRegistry.register_tool(
    name="get_positions",
    description="Get a list of all of your positions",
    input_schema=GetPositionsRequest,
)
async def handle_get_positions(request: dict):
    return await kalshi_client.get_positions(request=GetPositionsRequest(**request))


@ToolRegistry.register_tool(
    name="get_balance",
    description="Get the portfolio balance of the logged-in member in cents",
    input_schema=GetBalanceRequest,
)
async def handle_get_balance(request: dict):
    return await kalshi_client.get_balance()


@ToolRegistry.register_tool(
    name="get_orders",
    description="Get a list of all of your orders",
    input_schema=GetOrdersRequest,
)
async def handle_get_orders(request: dict):
    return await kalshi_client.get_orders(request=GetOrdersRequest(**request))


@ToolRegistry.register_tool(
    name="get_fills",
    description="Get a list of all of your order fills",
    input_schema=GetFillsRequest,
)
async def handle_get_fills(request: dict):
    return await kalshi_client.get_fills(request=GetFillsRequest(**request))


@ToolRegistry.register_tool(
    name="create_order",
    description="Create an order to buy or sell contracts in a market",
    input_schema=CreateOrderRequest,
)
async def handle_create_order(request: dict):
    return await kalshi_client.create_order(request=CreateOrderRequest(**request))


@ToolRegistry.register_tool(
    name="get_settlements",
    description="Get a list of all of your settlements",
    input_schema=GetSettlementsRequest,
)
async def handle_get_settlements(request: dict):
    return await kalshi_client.get_settlements(request=GetSettlementsRequest(**request))


@ToolRegistry.register_tool(
    name="get_event",
    description="Get details about a specific event by its ticker",
    input_schema=GetEventRequest,
)
async def handle_get_event(request: dict):
    return await kalshi_client.get_event(request=GetEventRequest(**request))


# ============================================================================
# Market Discovery Tools
# ============================================================================


@ToolRegistry.register_tool(
    name="search_markets",
    description="Search and filter Kalshi markets by various criteria (event, series, status, time ranges)",
    input_schema=SearchMarketsRequest,
)
async def handle_search_markets(request: dict):
    return await kalshi_client.markets.search(SearchMarketsRequest(**request))


@ToolRegistry.register_tool(
    name="get_market",
    description="Get detailed information about a specific market by ticker",
    input_schema=GetMarketRequest,
)
async def handle_get_market(request: dict):
    return await kalshi_client.markets.get(GetMarketRequest(**request))


@ToolRegistry.register_tool(
    name="get_orderbook",
    description="Get current bid/ask spreads and orderbook depth for a market",
    input_schema=GetOrderbookRequest,
)
async def handle_get_orderbook(request: dict):
    return await kalshi_client.markets.orderbook(GetOrderbookRequest(**request))


# ============================================================================
# Event/Series Tools
# ============================================================================


@ToolRegistry.register_tool(
    name="search_events",
    description="Search for events (collections of related markets) by series or status",
    input_schema=SearchEventsRequest,
)
async def handle_search_events(request: dict):
    return await kalshi_client.events.search(SearchEventsRequest(**request))


@ToolRegistry.register_tool(
    name="get_series",
    description="Get information about a market series (category/topic)",
    input_schema=GetSeriesRequest,
)
async def handle_get_series(request: dict):
    return await kalshi_client.events.get_series(GetSeriesRequest(**request))


# ============================================================================
# Order Management Tools
# ============================================================================


@ToolRegistry.register_tool(
    name="cancel_order",
    description="Cancel an existing order by its order ID",
    input_schema=CancelOrderRequest,
)
async def handle_cancel_order(request: dict):
    return await kalshi_client.orders.cancel(CancelOrderRequest(**request))


@ToolRegistry.register_tool(
    name="amend_order",
    description="Modify an existing order's price or quantity (atomic cancel + create operation)",
    input_schema=AmendOrderRequest,
)
async def handle_amend_order(request: dict):
    return await kalshi_client.orders.amend(AmendOrderRequest(**request))


@ToolRegistry.register_tool(
    name="batch_orders",
    description="Submit multiple orders atomically (all succeed or all fail, max 20 orders)",
    input_schema=BatchOrdersRequest,
)
async def handle_batch_orders(request: dict):
    return await kalshi_client.orders.batch(BatchOrdersRequest(**request))


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return ToolRegistry.get_tools()


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    handler = ToolRegistry.get_handler(name)
    return await handler(arguments)


async def run():
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="kalshi-server",
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


def main():
    import asyncio

    asyncio.run(run())
