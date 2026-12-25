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
