"""Run against a local instance with a disposable database."""

import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

url = "http://127.0.0.1:8000"
sample = json.load(open("data/intents.json"))[0]


def user(budget=500):
    c = httpx.Client(base_url=url, trust_env=False)
    token = c.post(
        "/api/eval/token", json=dict(sample["profile"], budget=budget)
    ).json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    return c


def chat(c, text):
    events = [
        json.loads(line)
        for line in c.post("/api/chat", json={"text": text}).text.splitlines()
    ]
    return [e["tool"] for e in events if "tool" in e]


async def test():
    a = user()
    b = user(10000)
    assert httpx.post(url + "/mcp", trust_env=False).status_code == 401
    async with httpx.AsyncClient(
        headers={"Authorization": a.headers["Authorization"]}, trust_env=False
    ) as client:
        async with streamable_http_client(url + "/mcp", http_client=client) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 8 and all(t.outputSchema for t in tools)
                assert (await session.call_tool("view_cart", {})).structuredContent[
                    "total"
                ] == 0
    assert chat(a, sample["text"]) == [
        "view_cart",
        "search_restaurants",
        "add_to_cart",
        "preview_order",
    ]
    cart = a.post("/api/tools/view_cart", json={}).json()
    assert 0 < cart["total"] < 300 and cart["eta_minutes"] <= 30
    assert (
        cart["items"][0]["veg_type"] == "veg"
        and "peanut" not in cart["items"][0]["allergens"]
    )
    assert a.post("/api/tools/track_order", json={}).is_error
    assert chat(a, "yes") == ["place_order"]
    order = a.post("/api/tools/track_order", json={}).json()
    assert b.post(
        "/api/tools/track_order", json={"order_id": order["order_id"]}
    ).is_error

    def tool(name, **args):
        return b.post("/api/tools/" + name, json=args)

    assert tool("add_to_cart", dish_id="D0001", quantity=7).is_success
    first = tool("preview_order").json()["confirmation_id"]
    assert tool("place_order", confirmation_id=first).is_error
    second = tool("preview_order", previous_confirmation_id=first).json()[
        "confirmation_id"
    ]
    assert a.post("/api/tools/place_order", json={"confirmation_id": second}).is_error
    assert tool("place_order", confirmation_id=second).is_success
    assert tool("place_order", confirmation_id=second).is_error
    assert tool("add_to_cart", dish_id="D0001").is_success
    stale = tool("preview_order").json()["confirmation_id"]
    assert tool("add_to_cart", dish_id="D0001").is_success
    assert tool("place_order", confirmation_id=stale).is_error
    high = user(6000)
    assert chat(high, "add D0001")[-1] == "preview_order"
    assert chat(high, "make it 7")[-1] == "preview_order"
    assert chat(high, "yes") == ["preview_order"]
    assert high.post("/api/tools/track_order", json={}).is_error
    assert chat(high, "yes") == ["place_order"]
    assert chat(high, "yes") == []
    assert chat(high, "cancel order") == ["track_order", "cancel_order"]
    h = user(1000)
    assert (
        chat(h, "Bhai 300 ke andar kuch teekha veg, peanuts nahi")[-1]
        == "preview_order"
    )
    assert h.post("/api/tools/view_cart", json={}).json()["total"] < 300
    chat(h, "Clear cart")
    chat(h, "add D0001")
    assert chat(h, "make it two")[-1] == "preview_order"
    assert chat(h, "swap the dosa for something less spicy")[-1] == "preview_order"
    changed = h.post("/api/tools/view_cart", json={}).json()["items"][0]
    assert changed["spice_level"] < 4 and changed["quantity"] == 2
    print("PASS: MCP, chat, checkout, isolation, replay and stale tickets")


asyncio.run(test())
