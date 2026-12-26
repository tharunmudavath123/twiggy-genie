"""Run separately so SDK lifespan and session quotas stay isolated."""

import os, time, unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import voice_tests as harness
from selection import resolve, corrections
from speech import failure
import httpx


class Selection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(harness.app))
        cls.enterClassContext(
            patch.dict(
                os.environ, LLM_API_KEY="", GROQ_STT_KEY="", VOICE_REUSE_GROQ="0"
            )
        )

    def setUp(self):
        # Independent virtual client in each case, no shared rate-limit counters.
        self.enterContext(patch.dict("app.windows", clear=True))
        harness.Voice.setUp(self)

    say = harness.Voice.say
    options = harness.Voice.options
    approve = harness.Voice.approve

    def start(self):
        self.say("Hey Jenny give me a dosa under 300")
        return self.options()

    def tools(self):
        return [e["tool"] for e in self.events if e.get("tool")]

    def test_shop_names_follow_cuisine(self):
        from commerce import R, MENUS
        from storefront import NAMES, _GROUPS, split_shop, display

        self.assertEqual(set(NAMES), set(R))
        self.assertEqual(len(set(NAMES.values())), len(R))
        for cuisine, shops in _GROUPS.items():
            for number, label in shops.items():
                rid = f"R{number:03}"
                self.assertEqual(R[rid]["cuisine"], cuisine)
                self.assertEqual(split_shop(label.lower())[0], rid)
                self.assertEqual(split_shop(R[rid]["name"].lower())[0], rid)
                for d in MENUS[rid]:
                    web = display(dict(d, restaurant=R[rid]["name"]))
                    self.assertEqual(web.pop("restaurant"), label)
                    self.assertEqual(web, d)

    def test_menu_includes_zero_spice(self):
        from commerce import MENUS

        expected = {d["id"] for d in MENUS["R031"] if d["veg_type"] == "veg"}
        dishes = self.c.get("/api/discovery", params={"restaurant": "R031"}).json()[
            "dishes"
        ]
        self.assertEqual({d["id"] for d in dishes}, expected)
        self.assertTrue(any(d["spice_level"] == 0 for d in dishes))

    def test_shop_search(self):
        for term in ("Biryani", "Dosa", "Chaat"):
            data = self.c.get("/api/discovery", params={"q": term}).json()
            self.assertNotIn("R031", {r["id"] for r in data["restaurants"]})
        for term in ("Mithai Express", "Biryani Express 31"):
            data = self.c.get("/api/discovery", params={"q": term}).json()
            self.assertEqual(
                [r["name"] for r in data["restaurants"]], ["Mithai Express"]
            )
            self.assertTrue(data["dishes"])
            self.assertTrue(all(d["restaurant_id"] == "R031" for d in data["dishes"]))

    def test_storefront_to_receipt(self):
        self.say("Show options from Dosa Corner")
        choices = next(e["options"] for e in self.events if "options" in e)
        self.assertTrue(all(d["restaurant_id"] == "R085" for d in choices))
        p = self.say("First one")
        self.assertEqual(p["summary"]["items"][0]["restaurant"], "Dosa Corner")
        self.approve(p)
        self.assertEqual(
            self.c.get("/api/history").json()[0]["cart"]["items"][0]["restaurant"],
            "Dosa Corner",
        )

    def test_eligible_cover(self):
        data = self.c.get("/api/discovery").json()
        for shop in data["restaurants"]:
            menu = self.c.get(
                "/api/discovery", params={"restaurant": shop["id"]}
            ).json()
            self.assertIn(shop["photo"], {d["name"] for d in menu["dishes"]})
            if shop["id"] == "R085":
                self.assertIn("Dosa", shop["photo"])

    def test_budget_recovery(self):
        self.start()
        self.say("First one")
        p = self.say("Make it two")
        self.assertIn("544", p["text"])
        self.assertNotIn("add_to_cart", self.tools())
        self.assertEqual(self.say("Keep it one")["summary"]["total"], 272)

    def test_new_search(self):
        self.start()
        self.say("first one")
        r = self.say("Give me chicken biryani under 300")
        self.assertFalse(r["summary"])
        search = next(
            e["input"] for e in self.events if e.get("tool") == "search_restaurants"
        )
        self.assertEqual(search["max_price"], 299)
        self.assertNotIn("add_to_cart", self.tools())
        self.assertFalse(any("options" in e for e in self.events))

    def test_replace_existing(self):
        self.start()
        self.say("first one")
        self.say("show paneer under 400")
        d = self.options()[0]
        self.assertIn("Replace", self.say("First one")["text"])
        self.assertNotIn("add_to_cart", self.tools())
        p = self.say("replace it")
        self.assertEqual([x["id"] for x in p["summary"]["items"]], [d["id"]])

    def test_budget_raise(self):
        self.start()
        self.say("first one")
        self.say("increase it to 600")
        self.assertEqual(self.say("make it two")["summary"]["total"], 544)

    def test_clear(self):
        self.start()
        self.say("First one")
        self.say("Start over")
        self.assertIn("empty", self.say("cart")["text"])

    def test_repeat(self):
        self.start()
        p = self.say("first one", turn="repeat-one")
        self.say("first one", turn="repeat-one")
        self.assertFalse(self.tools())
        self.assertEqual(
            self.say("cart")["summary"]["revision"], p["summary"]["revision"]
        )

    def test_restart(self):
        d = self.start()
        harness.states.pop(self.key)
        self.assertEqual(
            self.say("second one")["summary"]["items"][0]["id"], d[1]["id"]
        )

    def test_no_repeat_approval(self):
        self.start()
        p = self.say("First one")
        self.say("yes", p)
        self.assertNotIn("place_order", self.tools())
        self.assertNotIn("Order placed", self.approve(p)["text"])

    def test_stale_card(self):
        d = self.start()
        self.say("show paneer under 400")
        self.say("pick " + d[0]["id"], source="card")
        self.assertNotIn("add_to_cart", self.tools())

    def test_expiry(self):
        self.start()
        p = self.say("first one")
        harness.states[self.key]["ticket"]["expires_at"] = time.time() - 10
        self.assertNotIn("Order placed", self.approve(p)["text"])

    def test_clarify_then_size(self):
        d = self.start()
        self.assertIn("Large", self.say("I want Masala Dosa")["text"])
        self.assertEqual(self.say("large")["summary"]["items"][0]["id"], d[0]["id"])

    def test_reject_interim(self):
        self.start()
        self.say("first one", final=False)
        self.assertFalse(self.tools())

    def test_review_low_confidence(self):
        self.start()
        self.say("Pehla wala", confidence=0.6)
        self.assertFalse(self.tools())

    def test_revised_budget_search(self):
        self.start()
        self.assertEqual(self.say("under 500")["cap"], 499)
        self.assertTrue(all("Dosa" in x["name"] for x in self.options()))

    def test_hold_when_negative(self):
        self.start()
        self.say("don't add the second one")
        self.assertNotIn("add_to_cart", self.tools())

    def test_filter_trap(self):
        self.start()
        self.say("add first one without dairy")
        self.assertNotIn("add_to_cart", self.tools())

    def test_complete_meal(self):
        self.say("show a complete meal under 1200")
        plans = next(e["plans"] for e in self.events if "plans" in e)
        self.assertTrue(plans)
        self.assertTrue(
            all(
                p["total"] < 1200
                and sum(d["quantity"] * d["price"] for d in p["items"]) == p["total"]
                for p in plans
            )
        )


def example(text, index):
    def check(self):
        dishes = self.start()
        p = self.say(text)
        self.assertNotIn("search_restaurants", self.tools())
        self.assertNotIn("place_order", self.tools())
        self.assertFalse(any(e.get("planner") for e in self.events))
        if index is None:
            self.assertEqual(p["phase"], "AWAITING_CLARIFICATION")
            self.assertNotIn("add_to_cart", self.tools())
        else:
            self.assertEqual(
                self.tools(), ["view_cart", "add_to_cart", "preview_order"], text
            )
            self.assertEqual(p["summary"]["items"][0]["id"], dishes[index]["id"])
            self.assertEqual(p["phase"], "AWAITING_CONFIRMATION")

    return check


for idx, phrases in [
    (
        0,
        [
            "First one",
            "I'll take the first one",
            "Pehla wala",
            "option one",
            "Give me that",
            "Add that",
            "Yes, that one",
            "Wahi chahiye",
            "That's fine, go ahead",
            "yes",
            "large Masala Dosa",
            "Masala Dosa (Large)",
            "पहला",
            "మొదటిది",
        ],
    ),
    (
        1,
        [
            "Second one",
            "Dusra wala add karo",
            "option 2",
            "Go with Mysore Masala Dosa",
            "I want Mysore Masala Dosa",
            "the 2nd one",
            "doosra wala",
            "दूसरा",
            "రెండోది",
        ],
    ),
    (2, ["Option three", "third one", "option 3", "तीसरा", "మూడోది"]),
    (
        None,
        [
            "I want Masala Dosa",
            "Of Masala Dosa",
            "I would like to save Masala Dosa",
            "I would like to have Masala Dosa",
            "Masala Dosha",
            "Add the cheapest one",
            "Get me the fastest one",
            "Yes, place the order of Masala Dosa",
        ],
    ),
]:
    for n, phrase in enumerate(phrases):
        setattr(Selection, f"test_choice_{idx}_{n}", example(phrase, idx))


class Adapters(unittest.TestCase):
    def test_timeout(self):
        self.assertEqual(failure(httpx.ReadTimeout("slow")).status_code, 504)

    def test_busy(self):
        req = httpx.Request("POST", "https://example.invalid")
        self.assertEqual(
            failure(
                httpx.HTTPStatusError("", request=req, response=httpx.Response(429))
            ).status_code,
            429,
        )

    def test_provider_down(self):
        self.assertEqual(failure(httpx.ConnectError("offline")).status_code, 503)

    def test_corrections(self):
        self.assertEqual(corrections("hey jenny masala doso"), "masala dosa")
        self.assertEqual(corrections("briyani"), "biryani")

    def test_unique_price_and_speed(self):
        rows = [
            dict(id="a", price=30, eta_minutes=20),
            dict(id="b", price=40, eta_minutes=10),
        ]
        self.assertEqual(resolve("add the cheapest one", dict(options=rows)), rows[:1])
        self.assertEqual(
            resolve("get me the fastest one", dict(options=rows)), rows[1:]
        )
