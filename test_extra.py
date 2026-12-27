"""Independent policy, isolation, planner, party and optimizer regression scenarios."""

import asyncio, os, tempfile, unittest
from unittest.mock import patch
import httpx

tmp = tempfile.TemporaryDirectory()
os.environ.pop("DATABASE_URL", None)
if "storage" not in __import__("sys").modules:
    os.environ["DB"] = tmp.name + "/adversarial.db"
from app import create
import commerce as c
from agent import respond
from experience import optimize, Meal, preferences
from groups import share, contribute, Contribution, party, Party
from fastapi import HTTPException
from planner import extract


class Checks(unittest.TestCase):
    def setUp(self):
        self.login()
        self.state = {}
        self.events = []

    def login(self, **kw):
        p = c.Profile(
            **({"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]} | kw)
        )
        create(p)
        with c.db() as db:
            c.uid.set(db.execute("select max(id) from users").fetchone()[0])
        return c.uid.get()

    async def emit(self, e):
        self.events.append(e)

    async def call(self, name, **args):
        return getattr(c, name)(**args).model_dump()

    def say(self, t):
        with patch.dict(os.environ, LLM_API_KEY=""):
            return asyncio.run(respond(t, self.call, self.state, self.emit))

    def test_hinglish_dessert_limits(self):
        for word in ("meetha", "mitha", "mithai", "meethi"):
            with self.subTest(word=word):
                self.login(diet="nonveg")
                self.state = {}
                self.say(f"kuch {word} jain chahiye 200 ke neeche")
                item, = c.view_cart().items
                self.assertEqual(c.R[item.restaurant_id]["cuisine"], "Desserts")
                self.assertTrue(item.jain_friendly)
                self.assertEqual(item.veg_type, "veg")
                self.assertNotIn("peanut", item.allergens)
                self.assertLess(item.price, 200)
                self.assertEqual(self.state["cap"], 199)

    def test_hinglish_delivery_verb(self):
        for text, count in [
            ("do masala dosa bhej do", 2),
            ("mujhe do masala dosa bhej do", 2),
            ("masala dosa bhej do", 1),
            ("ek masala dosa bhej do", 1),
            ("दो मसाला डोसा भेज दो", 2),
            ("bhai teen masala dosa bhejo", 3),
        ]:
            with self.subTest(text=text):
                self.login(budget=1000)
                self.state = {}
                self.say(text)
                item, = c.view_cart().items
                self.assertEqual(item.quantity, count)
                self.assertEqual(item.name, "Masala Dosa")
                self.assertTrue(self.state.get("ticket"))

    def test_hinglish_declined_delivery(self):
        for text in ("do masala dosa mat bhejna", "masala dosa nahi bhejna",
                     "masala dosa mat bhej do"):
            self.say(text)
            self.assertFalse(c.view_cart().items)
            self.assertFalse(self.state.get("ticket"))

    def test_hinglish_two_dosas_over_limit(self):
        self.state["_profile"] = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]}
        reply = self.say("do masala dosa bhej do")
        self.assertIn("₹544", reply)
        self.assertIn("₹500", reply)
        self.assertFalse(c.view_cart().items)

    def test_rules_usage_explanation(self):
        from usage import usage_details
        details = usage_details([{"trace": [], "planner": ["local"]}])
        self.assertEqual(details["routing"], "rules_only")
        self.assertIn("No language model calls", details["explanation"])
        self.assertEqual(usage_details([])["routing"], "unverified")
        self.assertEqual(usage_details([{"trace": [{"planner":"fallback"}]}])["routing"], "fallback_only")

    def test_hinglish_order_within_limit(self):
        self.login(diet="nonveg")
        self.say("bhai kuch teekha veg order kar do 300 ke andar")
        cart = c.view_cart()
        self.assertEqual(len(cart.items), 1)
        item = cart.items[0]
        self.assertEqual(item.quantity, 1)
        self.assertEqual(item.veg_type, "veg")
        self.assertGreaterEqual(item.spice_level, 4)
        self.assertNotIn("peanut", item.allergens)
        self.assertLess(cart.total, 300)
        self.assertTrue(self.state.get("ticket"))

    def test_hinglish_negation(self):
        self.say("bhai kuch teekha veg order mat karna 300 ke andar")
        self.assertFalse(c.view_cart().items)
        self.assertFalse(self.state.get("ticket"))

    def test_hinglish_do_quantity(self):
        from dialogue import normalize_food
        self.assertEqual(normalize_food("do dosa order kar do"), "do dosa order karo")
        self.assertEqual(normalize_food("order do dosa"), "order do dosa")

    def test_allergy_article(self):
        from dialogue import conflict
        self.assertIn("an egg allergy", conflict("egg", {"allergens": ["egg"]}))
        self.assertIn("a peanut allergy", conflict("peanut", {"allergens": ["peanut"]}))

    def test_clear_documentation(self):
        self.assertIn('mode="clear"', c.add_to_cart.__doc__)
        c.add_to_cart("D0001")
        with self.assertRaises(ValueError):
            c.add_to_cart("")
        self.assertTrue(c.view_cart().items)
        self.assertFalse(c.add_to_cart("", mode="clear").items)

    def test_group_catalogue_link(self):
        c.add_to_cart("D0001")
        key = share()["code"]
        self.login()
        menu = contribute(Contribution(code=key))
        self.assertEqual(menu["restaurant_id"], "R001")
        self.assertEqual(menu["catalogue_name"], c.get_menu("R001").restaurants[0].name)
        self.assertEqual(menu["restaurant"], "Tiffin Hub")

    def test_usage_coverage(self):
        from usage import usage_details
        usage = usage_details([{"trace": [
            {"planner":"model", "input_tokens":23, "output_tokens":4, "usd":0.001},
            {"planner":"fallback", "usd":None},
        ]}])
        self.assertEqual(usage["known_input_tokens"], 23)
        self.assertEqual(usage["known_output_tokens"], 4)
        self.assertEqual(usage["cost_coverage"], "partial")
        self.assertEqual(usage["known_usd"], 0.001)
        self.assertEqual(usage_details([])["known_usd"], 0)
        self.assertIsNone(usage_details([{"trace":[{"planner":"fallback"}]}])["known_usd"])

    def test_recorded_run(self):
        from app import report
        self.assertEqual(report()["run"], "voice-stage")
        self.assertTrue(report()["recorded"])
        with self.assertRaises(HTTPException):
            report("../private")

    def test_servings_are_not_currency(self):
        from planner import Intent

        self.login(city="Hyderabad", diet="nonveg", allergens=[])
        with patch(
            "agent.extract",
            return_value=Intent(query="chicken biryani", cap=2, servings=2),
        ):
            self.say("chicken biryani for two")
        self.assertNotIn("cap", self.state)
        self.assertEqual(c.view_cart().items[0].quantity, 2)
        self.assertIn("ticket", self.state)

    def test_explicit_rupees_are_currency(self):
        from planner import Intent

        self.login(city="Hyderabad", diet="nonveg", allergens=[])
        with patch(
            "agent.extract",
            return_value=Intent(query="chicken biryani", cap=300),
        ):
            self.say("chicken biryani for 300 rupees")
        self.assertEqual(self.state.get("cap"), 300)

    def test_group(self):
        host = self.login(budget=2000)
        c.add_to_cart("D0001")
        key = c.preview_order().confirmation_id
        link = share()["code"]
        self.login()
        contribution = Contribution(code=link, dish_id="D0001")
        contribute(contribution)
        with self.assertRaises(HTTPException):
            contribute(contribution)
        with self.assertRaises(HTTPException):
            party(Party(code=link, action="plan"))
        self.assertEqual(party(Party(code=link))["total"], 686)
        party(Party(code=link, action="leave"))
        c.uid.set(host)
        self.assertEqual(c.view_cart().total, 343)
        with self.assertRaises(ValueError):
            c.place_order(key)

    def test_cross_cancel(self):
        c.add_to_cart("D0001")
        o = c.place_order(c.preview_order().confirmation_id)
        self.login()
        with self.assertRaises(ValueError):
            c.cancel_order(o.order_id)
        self.assertEqual(c.view_cart().total, 0)

    def test_stale_replacement(self):
        c.add_to_cart("D0001")
        with self.assertRaises(ValueError):
            c.add_to_cart("", items={"D0001": 1}, replace_cart=True, revision=0)
        self.assertEqual(c.view_cart().total, 343)

    def test_option_selection(self):
        self.say("show options under 300")
        self.say("add the second one")
        self.assertEqual(c.view_cart().items[0].id, self.state["options"][1]["id"])

    def test_distinct_conditions(self):
        self.say("Anna 300 lopala spicy veg food kavali")
        self.assertTrue(0 < c.view_cart().total < 300)
        self.assertGreaterEqual(c.view_cart().items[0].spice_level, 4)

    def test_rank_and_select(self):
        self.say("show options under 400")
        rows = self.state["options"].copy()
        self.assertEqual(len(rows), 3)
        with patch(
            "agent.extract", side_effect=AssertionError("Unexpected model call")
        ):
            for query, field, fn in [
                ("Which one is cheapest?", "price", min),
                ("Which is fastest?", "eta_minutes", min),
                ("Which has the highest rating?", "rating", max),
                ("ఏది త్వరగా వస్తుంది", "eta_minutes", min),
                ("सबसे सस्ता कौन सा है", "price", min),
            ]:
                with patch.object(
                    self, "call", side_effect=AssertionError("unexpected MCP call")
                ):
                    reply = self.say(query)
                self.assertIn(fn(rows, key=lambda d: d[field])["name"], reply)
                self.assertEqual(self.state["options"], rows)
            reply = self.say("Compare the first and second options")
            self.assertIn(rows[0]["name"], reply)
            self.assertIn(rows[1]["name"], reply)
            self.say("Add the third one.")
            self.assertEqual(c.view_cart().items[0].id, rows[2]["id"])
            self.assertIn(rows[2]["name"], self.say("Why did you recommend this?"))
            self.say("don't order yet")
            self.say("yes")
            self.assertTrue(c.view_cart().items)
            self.assertNotIn("ticket", self.state)

    def test_change_cost_and_spice(self):
        self.say("add D0001")
        self.say("make it two without exceeding my budget")
        self.assertEqual(c.view_cart().total, 343)
        self.say("replace it with something cheaper")
        cart = c.view_cart()
        self.assertTrue(0 < cart.total < 343)
        self.say("same as before but less spicy")
        self.assertEqual(c.view_cart().revision, cart.revision)
        if cart.items[0].spice_level > 1:
            self.assertTrue(
                all(
                    x["spice_level"] < cart.items[0].spice_level
                    for x in self.state["options"]
                )
            )

    def test_other_shop(self):
        self.say("show options")
        old = self.state["options"][0]["restaurant_id"]
        self.say("show alternatives from another restaurant")
        self.assertTrue(self.state["options"])
        self.assertTrue(all(x["restaurant_id"] != old for x in self.state["options"]))
        self.assertFalse(c.view_cart().items)

    def test_meal_variety(self):
        from experience import course, discover

        with c.db() as db:
            p = c.account(db)[1]
            results = optimize(p, {}, Meal(), preferences(db))
        self.assertTrue(results)
        self.assertEqual(len(set(x["signature"] for x in results)), len(results))
        for plan in results:
            self.assertTrue(
                all(course(d) in ("breakfast", "main") for d in plan["items"])
            )
            self.assertEqual(plan["variety"], 2)
        from types import SimpleNamespace

        names = discover(SimpleNamespace(state=SimpleNamespace(token="demo")))[
            "categories"
        ].values()
        self.assertEqual(len({n.split(" (")[0] for n in names}), len(names))

    def test_provider_retry_and_dedup(self):
        import planner

        async def run():
            hits = []

            async def attempt(text, emit, url, model, *args):
                hits.append(model)
                if len(hits) == 1:
                    response = httpx.Response(
                        429,
                        headers={"Retry-After": "45"},
                        request=httpx.Request("POST", url),
                    )
                    response.raise_for_status()
                return planner.Intent(query="idli"), dict(planner="model", usd=None)

            with (
                patch.dict(
                    os.environ,
                    LLM_URL="https://test.invalid",
                    LLM_API_KEY="test",
                    LLM_MODEL="a",
                    LLM_SECONDARY_MODEL="b",
                ),
                patch("planner.attempt", attempt),
            ):
                await asyncio.gather(
                    extract("request", self.emit), extract("request", self.emit)
                )
                self.assertEqual(hits, ["a", "b"])
                self.assertEqual(sum(x["attempts"] for x in self.events), 2)
                self.assertTrue(any(x.get("shared") for x in self.events))
                self.assertEqual(self.events[0]["prior_errors"], ["http_429"])

        asyncio.run(run())

    def test_provider_retry_after_bound(self):

        r = httpx.Response(
            429,
            headers={"Retry-After": "60"},
            request=httpx.Request("POST", "https://test.invalid"),
        )
        with (
            patch.dict(
                os.environ,
                LLM_URL="https://rate.invalid",
                LLM_API_KEY="test",
                LLM_SECONDARY_MODEL="",
            ),
            patch(
                "planner.attempt",
                side_effect=httpx.HTTPStatusError(
                    "rate", request=r.request, response=r
                ),
            ) as provider,
        ):
            asyncio.run(extract("test", self.emit))
            self.assertEqual(provider.call_count, 1)
            self.assertEqual(self.events[-1]["reason"], "http_429")
            self.assertEqual(self.events[-1]["planner"], "fallback")

    def test_timeout(self):
        with (
            patch.dict(os.environ, LLM_API_KEY="test"),
            patch(
                "planner.httpx.AsyncClient.stream",
                side_effect=httpx.ReadTimeout("slow"),
            ),
        ):
            asyncio.run(extract("something", self.emit))
        self.assertEqual(self.events[-1]["planner"], "fallback")
        self.assertFalse(c.view_cart().items)


def case(name, func, arg):
    def run(self):
        func(self, arg)

    setattr(Checks, "test_" + name, run)


def negative(self, t):
    self.say("add D0001")
    self.say(t)
    self.assertNotIn("ticket", self.state)
    with self.assertRaises(ValueError):
        c.track_order()


def browse(self, t):
    self.say(t)
    self.assertFalse(c.view_cart().items)
    self.assertNotIn("ticket", self.state)
    self.assertTrue(self.state.get("options"))


def blocked(self, args):
    with self.assertRaises(ValueError):
        c.add_to_cart(**args)
    self.assertEqual(c.view_cart().revision, 0)


def invalid(self, profile):
    with self.assertRaises(ValueError):
        self.login(**profile)


def alias(self, label):
    self.login(allergens=[label, "dairy", "soy"])
    with self.assertRaisesRegex(ValueError, "ALLERGEN"):
        c.add_to_cart("D0010")


def solve(self, config):
    n, city = config
    self.login(city=city, budget=4500)
    with c.db() as db:
        p = c.account(db)[1]
        results = optimize(
            p, {}, Meal(people=n, budget=4000, minutes=60), preferences(db)
        )
    self.assertTrue(1 <= len(results) <= 3)
    for plan in results:
        self.assertEqual(sum(x["quantity"] for x in plan["items"]), n)
        self.assertEqual(len({x["restaurant_id"] for x in plan["items"]}), 1)
        self.assertTrue(all(c.safe(x, p.diet, p.allergens) for x in plan["items"]))
        self.assertEqual(
            plan["total"], sum(x["price"] * x["quantity"] for x in plan["items"])
        )
        self.assertLessEqual(plan["total"], 4000)
        self.assertLessEqual(plan["eta"], 60)


def impossible(self, pair):
    city, kind = pair
    self.login(
        city=city,
        diet="nonveg" if kind == "biryani" else "veg",
        allergens=[] if kind == "biryani" else ["tree_nut"],
    )
    response = self.say(
        "chicken biryani for two" if kind == "biryani" else "a dessert under 150"
    )
    self.assertFalse(c.view_cart().items)
    self.assertNotIn("ticket", self.state)
    alternatives = c.search_restaurants(
        max_price=250 if kind == "biryani" else 149
    ).dishes
    self.assertEqual(bool(self.state.get("options")), bool(alternatives))
    if not alternatives:
        self.assertIn("budget", response)


for fn, values in [
    (
        negative,
        [
            "not yet",
            "yes, but remove the dessert",
            "wait",
            "show me another option",
            "don't place the order",
            "yes, change it to three",
            "no",
            "nahi",
            "stop",
            "cancel preview",
            "order mat karna",
        ],
    ),
    (
        browse,
        [
            "compare the cheapest and fastest options",
            "show spicy options",
            "don't order yet, just show me the options",
            "order mat karna, sirf options dikhao",
            "Bhai ₹300 ke andar spicy veg food dikhao",
            "show vegetarian dishes without dairy",
            "suggest something similar without dairy",
        ],
    ),
    (
        blocked,
        [
            dict(dish_id=i)
            for i in ["D0002", "D0010", "D0301", "D0000", "D9999", "R001", ""]
        ]
        + [dict(dish_id="D0001", quantity=i) for i in [-10, 0, 2, 101]]
        + [
            dict(dish_id="", items=x)
            for x in [{}, {"D0001": 0}, {"D0001": 1, "D0010": 1}, {"D0001": -1}]
        ],
    ),
    (alias, ["Groundnuts", "Moongfali", "nuts", " PEANUT ", "peanuts"]),
    (
        invalid,
        [
            dict(city="unknown"),
            dict(diet="free"),
            dict(allergens=["mystery"]),
            dict(lat=12),
            dict(lng=182),
            dict(budget=0),
            dict(budget=-1),
            dict(budget=100001),
        ],
    ),
    (solve, [(n, city) for n in (2, 4) for city in sorted(c.cities)]),
    (
        impossible,
        [
            ("Delhi", "biryani"),
            ("Pune", "biryani"),
            ("Mumbai", "dessert"),
            ("Hyderabad", "dessert"),
        ],
    ),
]:
    for i, arg in enumerate(values):
        case(fn.__name__ + "_" + str(i), fn, arg)
