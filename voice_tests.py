"""Exercise actual chat, MCP and commerce with isolated accounts."""

import os, sys, tempfile, time, unittest, json, uuid
from unittest.mock import patch
from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
if "storage" not in sys.modules:
    os.environ.pop("DATABASE_URL", None)
    os.environ["DB"] = tmp.name + "/voice.db"
from app import app, states
from commerce import digest


class Voice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))
        cls.enterClassContext(
            patch.dict(
                os.environ, LLM_API_KEY="", GROQ_STT_KEY="", VOICE_REUSE_GROQ="0"
            )
        )

    def setUp(self):
        self.c = self.client
        token = self.c.post(
            "/api/eval/token",
            json=dict(city="Bengaluru", diet="veg", allergens=[], budget=6000),
        ).json()["token"]
        self.c.headers["Authorization"] = "Bearer " + token
        self.key = digest(token)

    def say(self, text, prev=None, **kw):
        v = (
            dict(
                source="browser",
                turn=str(uuid.uuid4()),
                confidence=0.99,
                final=True,
                awaiting=bool(prev),
            )
            | kw
        )
        res = self.c.post(
            "/api/chat",
            json=dict(text=text, voice=v, approval=prev and prev["approval"]),
        )
        self.events = list(map(json.loads, res.raise_for_status().text.splitlines()))
        return self.events[-1]

    def approve(self, p, **kw):
        return self.say("confirm " + p["challenge"], p, **kw)

    def test_hinglish_sweets(self):
        p = self.say("kuch meetha jain chahiye 200 ke neeche")
        self.assertEqual(p["cap"], 199)
        items = self.options()
        self.assertTrue(items)
        self.assertTrue(all(x["jain_friendly"] and x["price"] < 200 for x in items))
        self.assertFalse(any(e.get("tool") == "place_order" for e in self.events))

    def test_hinglish_two_dosas(self):
        self.say("do masala dosa bhej do")
        first = self.options()[0]
        order = self.say("pehla wala")
        item, = order["summary"]["items"]
        self.assertEqual(item["id"], first["id"])
        self.assertEqual(item["quantity"], 2)
        self.assertFalse(any(e.get("tool") == "place_order" for e in self.events))

    def test_hinglish_request_and_followup(self):
        q = self.say("bhai kuch teekha veg order kar do 300 ke andar")
        self.assertEqual(q["cap"], 299)
        dishes = self.options()
        self.assertTrue(dishes)
        self.assertTrue(all(d["spice_level"] >= 4 and d["veg_type"] == "veg"
                            and d["price"] < 300 for d in dishes))
        selected = self.say("pehla wala")
        self.assertEqual(selected["summary"]["items"][0]["id"], dishes[0]["id"])

    def test_public_liveness_only(self):
        for url in ["/health", "/api/health"]:
            self.assertEqual(self.c.get(url, headers={"Authorization": ""}).json(), {"status":"ok"})
        self.assertEqual(self.c.get("/api/profile", headers={"Authorization": ""}).status_code, 401)

    def test_spoken_currency(self):
        p = self.say("Show me something spicy under three hundred rupees")
        self.assertEqual(p["cap"], 299)
        self.assertIsNone(p["summary"])

    def test_english(self):
        self.say("Find spicy vegetarian food under ₹300")
        choices = next(e["options"] for e in self.events if "options" in e)
        self.assertIn("Fastest", self.say("Which one is fastest?")["text"])
        self.assertFalse(any(e.get("tool") for e in self.events))
        self.assertEqual(
            self.say("Add that")["summary"]["eta_minutes"],
            min(x["eta_minutes"] for x in choices),
        )
        self.assertLessEqual(self.say("Show my cart")["summary"]["total"], 300)
        self.assertIsNone(self.say("Don't order yet")["summary"])

    def test_hinglish(self):
        self.say("Bhai 500 ke andar do logon ke liye dinner dikhao")
        self.assertIn("Lowest price", self.say("Sabse sasta kaunsa hai?")["text"])
        p = self.say("Wahi add karo")["summary"]
        self.assertLessEqual(p["total"], 500)
        self.assertEqual(p["items"][0]["quantity"], 2)
        self.assertEqual(
            self.say("Ek item hata do")["summary"]["items"][0]["quantity"], 1
        )

    def test_telugu(self):
        self.say("Anna 300 lopala veg food kavali")
        self.assertIn("Fastest", self.say("Fast ga vachedi edi?")["text"])
        self.assertLessEqual(
            self.say("Adi cart lo add cheyyi")["summary"]["total"], 300
        )
        self.assertIsNone(self.say("Inka order cheyyaku")["summary"])

    def test_allergy(self):
        self.say("I am allergic to peanuts")
        self.say("Find something spicy")
        self.assertIn("conflict", self.say("add D0010")["text"])
        self.assertIn("empty", self.say("cart")["text"])

    def test_repeated(self):
        self.say("add D0001", turn="repeat-id")
        self.assertIn("Already", self.say("add D0001", turn="repeat-id")["text"])
        self.assertEqual(self.say("cart")["summary"]["items"][0]["quantity"], 1)

    def test_expired(self):
        p = self.say("add D0001")
        states[self.key]["ticket"]["expires_at"] = time.time() - 1
        self.assertIn("no longer", self.approve(p)["text"])

    def test_stale(self):
        p = self.say("add D0001")
        self.say("make it two")
        self.assertIn("outdated", self.approve(p)["text"])

    def test_uncertain(self):
        for kw in [
            dict(confidence=None),
            dict(confidence=0.8),
            dict(source="whisper"),
            dict(final=False),
        ]:
            p = self.say("cart") if states.get(self.key) else self.say("add D0001")
            self.assertNotIn("Order placed", self.approve(p, **kw)["text"])
        self.assertIn(
            "Order placed", self.say("yes", self.say("cart"), source="button")["text"]
        )

    def test_high_value(self):
        self.say("add D0001")
        p = self.say("make it 7")
        self.assertTrue(p["summary"]["requires_second_confirmation"])
        p = self.approve(p)
        self.assertFalse(p["summary"]["requires_second_confirmation"])
        self.assertIn("Order placed", self.approve(p)["text"])
        self.assertNotIn("Order placed", self.approve(p)["text"])

    def test_no(self):
        self.say("add D0001")
        for t in [
            "yes",
            "yes, but remove the dessert",
            "Maybe",
            "Haan, lekin quantity change karo",
            "Wait",
            "Cancel that",
            "Not yet",
            "Don't order",
            "Yes, change it to three",
            "Show me something else",
        ]:
            r = self.say(t, self.say("cart"))
            self.assertNotIn("Order placed", r["text"])
            self.assertFalse(any(e.get("tool") == "place_order" for e in self.events))

    def test_audio_consent(self):
        url = "/api/speech/transcribe?engine=whisper"
        self.assertEqual(self.c.post(url).status_code, 403)
        self.assertEqual(
            self.c.post(url, headers={"x-voice-consent": "whisper"}).status_code, 503
        )

    def options(self):
        return next(e["options"] for e in self.events if "options" in e)

    def test_dish_name_and_contractions(self):
        self.say("Hey Jenny give me a dosa us under 300")
        dishes = self.options()
        self.assertTrue(
            dishes
            and all("dosa" in d["name"].lower() and d["price"] < 300 for d in dishes)
        )
        for query in (
            "Which one's cheapest?",
            "which ones cheapest",
            "What's the least expensive?",
        ):
            answer = self.say(query)["text"]
            self.assertIn("Lowest price", answer)
            self.assertFalse(any("tool" in e for e in self.events))
            for d in dishes:
                if d["price"] == min(i["price"] for i in dishes):
                    self.assertIn(d["name"], answer)

    def test_native_script(self):
        for query in ("तीन सौ रुपये से कम में डोसा दिखाओ", "మూడు వందల లోపు దోస చూపించు"):
            self.assertEqual(self.say(query)["cap"], 299)
            dishes = self.options()
            self.assertTrue(dishes and all("dosa" in d["name"].lower() for d in dishes))
        self.assertIn("peanut", self.say("मुझे मूंगफली से एलर्जी है")["text"])
        self.assertIn("peanut", self.say("నాకు పల్లీలు అలెర్జీ ఉంది")["text"])

    def test_spoken_ordinals(self):
        self.say("show dosas under 400")
        d = self.options()[1]
        self.say("the 2nd one")
        self.assertEqual(self.options()[0]["id"], d["id"])
        r = self.say("Pick " + d["id"], source="card", confidence=None)
        self.assertEqual(r["summary"]["items"][0]["id"], d["id"])

    def test_uncertain_cart_edit_and_negative(self):
        self.say("show vegetarian food")
        for text in ["add the first one", "make it two", "add D0001"]:
            self.assertIn("review", self.say(text, confidence=0.78)["text"])
        self.say("don't add the first one")
        self.assertIn("empty", self.say("cart")["text"])

    def test_referenced_choice(self):
        self.say("show vegetarian options under 400")
        fastest = min(self.options(), key=lambda d: d["eta_minutes"])
        p = self.say("Add that")
        self.assertEqual(p["summary"]["items"][0]["id"], fastest["id"])

    def test_hinglish_quantity(self):
        self.say("Do paneer dishes chahiye, total 500 se kam.")
        self.assertTrue(
            all(
                "paneer" in d["name"].lower() and d["price"] * 2 < 500
                for d in self.options()
            )
        )
        self.assertIn("Lowest price", self.say("Isme sabse sasta kaunsa hai?")["text"])
        self.assertEqual(
            self.say("Rendu add cheyyi.")["summary"]["items"][0]["quantity"], 2
        )

    def test_cpu_english_is_opt_in(self):
        import speech
        from pathlib import Path

        with tempfile.TemporaryDirectory() as root:
            location = Path(root) / "legacy"
            location.mkdir()
            with patch.dict(os.environ, VOSK_PATH=str(location), LOCAL_WHISPER_PATH=""):
                self.assertIsNone(speech.cpu_weights())
                weights = Path(root) / "ggml-base.en-q5_1.bin"
                weights.touch()
                self.assertEqual(speech.cpu_weights(), weights)
                self.assertEqual(speech.config()["local_model"], "Whisper base.en")
                with patch.dict(os.environ, LOCAL_WHISPER_PATH=root):
                    self.assertIsNone(speech.cpu_weights())

    def test_cpu_transcript_has_no_approval_confidence(self):
        import speech
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        with patch("speech.cpu_weights", return_value=True), patch("speech.model") as model:
            array_lib = MagicMock()
            array_lib.abs.return_value = 0.1
            array_lib.argmax.return_value = 0
            with patch.dict(sys.modules, numpy=array_lib):
                model.return_value.transcribe.return_value = [SimpleNamespace(text="confirm 1234")]
                result = speech.local_decode(bytes(16000))
                self.assertTrue(result["review"])
                self.assertIsNone(result["confidence"])
                self.assertEqual(result["source"], "local")

    def test_recognized_size_followup(self):
        self.say("Hey Jenny give me a dosa under 300")
        p = self.say("Yes, I would like to say Masala Dosa, that's it.")
        self.assertEqual(p["phase"], "AWAITING_CLARIFICATION")
        self.assertFalse(any("tool" in e for e in self.events))
        self.assertEqual(len(p["voice_choices"]), 2)
        q = self.say("the regular one")
        self.assertEqual(q["summary"]["items"][0]["name"], "Masala Dosa")
        self.assertEqual([e["tool"] for e in self.events if "tool" in e],
                         ["view_cart", "add_to_cart", "preview_order"])

    def test_choose_another_preserves_food(self):
        self.say("show dosa under 300")
        q = self.say("To choose another")
        self.assertTrue(q["voice_choices"])
        self.assertTrue(all("dosa" in d["name"].lower() and d["price"] < 300
                            for d in q["voice_choices"]))
        self.assertFalse(any("tool" in e for e in self.events))

    def test_acknowledgement_does_not_guess(self):
        self.say("show dosa under 300")
        q = self.say("Yes please do")
        self.assertEqual(q["phase"], "AWAITING_CLARIFICATION")
        self.assertEqual(len(q["voice_choices"]), 3)
        self.assertFalse(any("tool" in e for e in self.events))

    def test_uncertain_verb_no_cart_mutation(self):
        self.say("show dosa under 300")
        p = self.say("Yes I would like to say Masala Dosa large")
        self.assertFalse(any("tool" in e for e in self.events))
        self.assertEqual(p["phase"], "AWAITING_CLARIFICATION")
        self.assertEqual(len(p["voice_choices"]), 1)

    def test_conversational_cart_selection(self):
        self.enterContext(patch.dict("app.windows", clear=True))
        for text, index in [
            ("add the third one to cart now", 2),
            ("first 1", 0),
            ("second 1", 1),
            ("Can I have the first one?", 0),
            ("I need the first one", 0),
            ("go for the third one", 2),
            ("yes please add the first one", 0),
            ("add the first one and place the order", 0),
            ("I want to go with the third one", 2),
            ("the third one add it to cart", 2),
            ("add one masala dosa large", 0),
            ("add the first one to my cart please", 0),
            ("I will go with the first one", 0),
            ("first one add to cart", 0),
            ("add option number 2", 1),
            ("I want to order the second one", 1),
            ("place order for the second one", 1),
            ("put the third one in my cart", 2),
            ("go ahead with the third one", 2),
            ("dusra wala cart mein add karo", 1),
        ]:
            with self.subTest(text=text):
                self.say("show dosa under 300")
                rows = next(e["options"] for e in self.events if "options" in e)
                result = self.say(text)
                self.assertEqual(
                    [e["tool"] for e in self.events if "tool" in e],
                    ["view_cart", "add_to_cart", "preview_order"],
                )
                self.assertEqual(result["summary"]["items"][0]["id"], rows[index]["id"])
                self.say("clear cart")

    def test_cart_review_rephrases_never_charge(self):
        self.enterContext(patch.dict("app.windows", clear=True))
        p = self.say("add D0001")
        for text in ("place the order", "yes place the order", "confirm my order",
                     "please place my order", "what is my total", "how much",
                     "add to cart", "order kar do"):
            with self.subTest(text=text):
                old = p
                p = self.say(text, old)
                self.assertEqual(p["summary"]["total"], old["summary"]["total"])
                self.assertEqual([e["tool"] for e in self.events if "tool" in e],
                                 ["view_cart", "preview_order"])
        self.assertIn("Order placed", self.approve(p)["text"])
        self.assertNotIn("Order placed", self.approve(p)["text"])

    def test_unspecified_add_needs_a_choice(self):
        self.enterContext(patch.dict("app.windows", clear=True))
        self.say("show dosa under 300")
        self.assertIn("Which option", self.say("add to cart")["text"])
        self.assertFalse(any(e.get("tool") == "add_to_cart" for e in self.events))
        self.assertTrue(self.say("second one")["summary"])

    def test_reject_qualified_add(self):
        self.enterContext(patch.dict("app.windows", clear=True))
        for text in ("do not add the first one to my cart please",
                     "add the second one to my cart without peanuts",
                     "do not place the order"):
            self.say("show dosa under 300")
            self.say(text)
            self.assertFalse(any(e.get("tool") in ("add_to_cart", "place_order")
                                 for e in self.events))
