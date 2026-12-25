"""Simulated purchase and cancellation after creating a fresh disposable evaluation user."""

import asyncio, sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def probe(base):
    async with httpx.AsyncClient(
        timeout=90, trust_env=base.startswith("https")
    ) as client:
        assert (await client.get(base + "/healthz")).raise_for_status().json()[
            "status"
        ] == "ok"
        assert (await client.post(base + "/mcp")).status_code == 401
        token = (
            (
                await client.post(
                    base + "/api/eval/token",
                    json=dict(
                        diet="veg", city="Bengaluru", budget=500, allergens=["peanut"]
                    ),
                )
            )
            .raise_for_status()
            .json()["token"]
        )
        client.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(base + "/mcp", http_client=client) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 8 and all(t.outputSchema for t in tools)
                r = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert any(x["id"] == "D0001" for x in r.structuredContent["dishes"])

                async def tool(name, **args):
                    result = await session.call_tool(name, args)
                    assert not result.isError, name
                    return result.structuredContent

                assert (
                    await tool(
                        "search_restaurants", min_spice=4, max_price=300, max_eta=30
                    )
                )["dishes"]
                assert (await tool("add_to_cart", dish_id="D0001"))["total"] == 343
                assert (await tool("view_cart"))["total"] == 343
                assert (await session.call_tool("place_order", {})).isError
                q = await tool("preview_order")
                assert q["total"] == 343
                receipt = await tool(
                    "place_order", confirmation_id=q["confirmation_id"]
                )
                args = {"order_id": receipt["order_id"]}
                assert (await tool("track_order", **args))["cart"]["total"] == 343
                assert (await tool("cancel_order", **args))["status"] == "CANCELLED"
                assert (
                    await session.call_tool(
                        "place_order", {"confirmation_id": q["confirmation_id"]}
                    )
                ).isError
                print(
                    "PASS health, bearer, discovery, eight tools, simulated checkout, cancellation and replay rejection"
                )


if __name__ == "__main__":
    asyncio.run(probe(sys.argv[1].rstrip("/")))
