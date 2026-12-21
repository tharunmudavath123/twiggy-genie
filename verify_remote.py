"""Read-only MCP probe after creating a fresh disposable evaluation user."""

import asyncio, sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def probe(base):
    async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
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
                print("Verified health, auth, all eight schemas and the R001 menu.")


if __name__ == "__main__":
    asyncio.run(probe(sys.argv[1].rstrip("/")))
