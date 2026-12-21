"""Run in a separate process. All database tests use a disposable SQLite file."""

import os, tempfile, unittest, json, asyncio
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import httpx

tmp = tempfile.TemporaryDirectory()
os.environ["DB"] = tmp.name + "/test.db"
from commerce import (
    D,
    R,
    uid,
    db,
    search_restaurants,
    add_to_cart,
    preview_order,
    place_order,
    track_order,
    cancel_order,
    view_cart,
    Profile,
)
from app import create
from planner import extract


class CommerceTests(unittest.TestCase):
    def setUp(self):
        self.login()

    def login(self, **options):
        create(
            Profile(**({"city": "Bengaluru", "diet": "veg", "budget": 6000} | options))
        )
        with db() as c:
            self.owner = c.execute("select max(id) from users").fetchone()[0]
        uid.set(self.owner)

    def test_restrictions(self):
        for d in D.values():
            r = R[d["restaurant_id"]]
            if r["city"] == "Bengaluru" and (
                not r["is_open"] or d["veg_type"] != "veg"
            ):
                with self.assertRaises(ValueError):
                    add_to_cart(d["id"])
        for label in (
            "peanut",
            "egg",
            "gluten",
            "soy",
            "tree_nut",
            "dairy",
            "shellfish",
        ):
            d = next(
                d
                for d in D.values()
                if label in d["allergens"] and R[d["restaurant_id"]]["is_open"]
            )
            self.login(
                diet="nonveg", city=R[d["restaurant_id"]]["city"], allergens=[label]
            )
            with self.assertRaisesRegex(ValueError, "conflict"):
                add_to_cart(d["id"])
        self.login(diet="jain")
        with self.assertRaisesRegex(ValueError, "conflict"):
            add_to_cart("D0001")
        self.login(diet="eggetarian")
        for d in search_restaurants(limit=100).dishes:
            self.assertNotEqual(d.veg_type, "nonveg")

    def test_budget_and_expiry(self):
        self.login(budget=500)
        add_to_cart("D0001")
        with self.assertRaisesRegex(ValueError, "budget"):
            add_to_cart("D0001")
        self.assertEqual(view_cart().total, 343)
        q = preview_order()
        with patch("commerce.time.time", return_value=q.expires_at + 1):
            with self.assertRaisesRegex(ValueError, "expired"):
                place_order(q.confirmation_id)

    def test_lifecycle_and_cancel(self):
        for phase in (0, 1):
            add_to_cart("D0001")
            o = place_order(preview_order().confirmation_id)
            if phase == 0:
                self.assertEqual(cancel_order(o.order_id).status, "CANCELLED")
                continue
            with db() as c:
                start = c.execute(
                    "SELECT created FROM orders WHERE id=?", (o.order_id,)
                ).fetchone()[0]
            for i, status in enumerate(
                ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
            ):
                with patch("commerce.time.time", return_value=start + 12 * i):
                    self.assertEqual(track_order().status, status)
                    if i >= 2:
                        with self.assertRaises(ValueError):
                            cancel_order(o.order_id)

    def test_atomic_checkout(self):
        add_to_cart("D0001")
        key = preview_order().confirmation_id

        def submit(_):
            uid.set(self.owner)
            try:
                place_order(key)
                return 1
            except ValueError:
                return 0

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(submit, range(4))), 1)

    def test_injection_and_filters(self):
        self.assertTrue(all("description" not in r for r in R.values()))
        hits = search_restaurants(max_eta=30, min_rating=4, max_price=300, min_spice=4)
        self.assertTrue(hits.dishes)
        for x in hits.dishes:
            self.assertTrue(
                x.eta_minutes <= 30
                and x.price <= 300
                and x.spice_level >= 4
                and R[x.restaurant_id]["rating"] >= 4
            )

    def test_generic_model_query(self):
        from agent import respond
        from planner import Intent
        import commerce

        async def call(name, **args):
            return getattr(commerce, name)(**args).model_dump()

        with patch(
            "agent.extract",
            return_value=Intent(query="spicy vegetarian meal", diet="veg"),
        ):
            result = asyncio.run(
                respond(
                    "Find a spicy vegetarian meal under ₹300 within 30 minutes, no peanuts",
                    call,
                    {},
                    None,
                )
            )
        self.assertIn("Say yes", result)
        cart = view_cart()
        self.assertLess(cart.total, 300)
        self.assertLessEqual(cart.eta_minutes, 30)
        self.assertNotIn("peanut", cart.items[0].allergens)

    def test_model_contract(self):
        async def run():
            log = asyncio.Queue()

            def reply(request):
                payload = json.loads(request.content)
                self.assertEqual(
                    [x["function"]["name"] for x in payload["tools"]], ["find_food"]
                )
                args = (
                    {"query": "dosa"}
                    if payload["messages"][-1]["content"] == "breakfast"
                    else {"place_order": True}
                )
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "tool_calls": [
                                        {
                                            "function": {
                                                "name": "find_food",
                                                "arguments": json.dumps(args),
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                )

            client = httpx.AsyncClient
            with (
                patch.dict(os.environ, {"LLM_API_KEY": "test"}),
                patch(
                    "planner.httpx.AsyncClient",
                    lambda **kw: client(transport=httpx.MockTransport(reply), **kw),
                ),
            ):
                self.assertEqual((await extract("breakfast", log.put)).query, "dosa")
                self.assertEqual((await log.get())["planner"], "model")
                self.assertFalse((await extract("bad", log.put)).query)
                self.assertEqual((await log.get())["planner"], "fallback")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
