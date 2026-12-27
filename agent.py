"""Bounded natural-language planner. Only a standalone affirmative can commit."""

import re
import time

from commerce import D, R, normalize, safe
from planner import extract
from storefront import split_shop
from dialogue import (
    nearby,
    normalize_food,
    navigate,
    entity,
    unknown,
    conflict,
    unavailable,
    view,
)
from selection import resolve, corrections, clarify, phase, PHASES


DISH_NAMES = sorted(
    {d["name"].lower().split(" (")[0] for d in D.values()}, key=lambda x: (-len(x), x)
)


# Canonicalize common speech spellings before the existing intent parser.
FOOD_WORDS = {
    "डोसा": "dosa",
    "दोसा": "dosa",
    "దోస": "dosa",
    "దోసె": "dosa",
    "దోశ": "dosa",
    "इडली": "idli",
    "ఇడ్లీ": "idli",
    "పనీర్": "paneer",
    "पनीर": "paneer",
    "बिरयानी": "biryani",
    "బిర్యానీ": "biryani",
    "चिकन": "chicken",
    "చికెన్": "chicken",
    "वेज": "veg",
    "వెజ్": "veg",
    "मसाला": "masala",
    "మసాలా": "masala",
    "मूंगफली": "peanut",
    "मूँगफली": "peanut",
    "వేరుశెనగ": "peanut",
    "పల్లీలు": "peanut",
    "groundnuts": "peanut",
    "groundnut": "peanut",
    "moongfali": "peanut",
}
SMALL = {
    w: n
    for words in [
        "zero one two three four five six seven eight nine",
        "शून्य एक दो तीन चार पाँच छह सात आठ नौ",
        "సున్నా ఒక రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది",
        "shunya ek do teen chaar paanch chhe saat aath nau",
    ]
    for n, w in enumerate(words.split())
}
SMALL.update(
    {"पांच": 5, "ఐదు": 5, "oka": 1, "rendu": 2, "moodu": 3, "naalugu": 4, "aidu": 5}
)
HUNDREDS = re.compile(
    r"(?<!\S)(" + "|".join(SMALL) + r") (?:hundred|sau|सौ|వందలు|వందల|vandalu)(?=\s|$)"
)


def canonical(t):
    t = re.sub(r"^(?:hey|hi|hello) (?:genie|jenny|jeannie|geni)[, ]+", "", t)
    t = re.sub(r"\b(which|what) (?:one's|ones)\b", r"\1 one is", t)
    t = re.sub(r"\b(which|what)'s\b", r"\1 is", t)
    t = re.sub(
        r"\b(1st|2nd|3rd)\b",
        lambda m: {"1st": "first", "2nd": "second", "3rd": "third"}[m[0]],
        t,
    )
    t = re.sub(
        r"\b(add|choose|remove) (?:the )?(?:option|item|dish|number) (one|two|three|[123])$",
        lambda m: (
            m[1]
            + " "
            + {
                "one": "first",
                "two": "second",
                "three": "third",
                "1": "first",
                "2": "second",
                "3": "third",
            }[m[2]]
            + (" item" if m[1] == "remove" else "")
        ),
        t,
    )
    t = HUNDREDS.sub(lambda m: str(SMALL[m[1]] * 100), t)
    t = " ".join(FOOD_WORDS.get(w, w) for w in t.split())
    t = re.sub(
        r"peanut (?:से एलर्जी|की एलर्जी|అలెర్జీ|నాకు అలెర్జీ|se allergy)", "allergic to peanut", t
    )
    t = re.sub(r"peanut (?:नहीं|వద్దు|లేకుండా|nahi|vaddu)", "no peanuts", t)
    t = re.sub(
        r"^(?:मुझे|నాకు|mujhe) allergic to peanut(?: है| ఉంది| hai)?$",
        "allergic to peanut",
        t,
    )
    return t


def describe(x):
    return f"{x['name']} at {x['restaurant']} · ₹{x['price']} · {x['eta_minutes']} min · ★ {x['rating']}"


def compare(t, state):
    choices = state.get("options", [])
    if not choices:
        return
    if re.fullmatch(
        r"(?:compare |difference between |compare options? )(?:the )?(?:first|1|one)(?: option)? (?:and|vs\.?|with) (?:the )?(?:second|2|two)(?: options?)?",
        t,
    ):
        if len(choices) < 2:
            return "Only one option was shown. Would you like more choices?"
        a, b = choices[:2]
        return f"1. {describe(a)}\n2. {describe(b)}\nPrice difference ₹{abs(a['price'] - b['price'])} · delivery difference {abs(a['eta_minutes'] - b['eta_minutes'])} min."
    if re.fullmatch(
        r"why(?: did you)? (?:recommend|choose|pick|suggest)(?:ed)?(?: this| it| that| this dish)?|why this(?: one)?|kyun|क्यों|ఎందుకు",
        t,
    ):
        x = state.get("focus") or choices[0]
        return f"{describe(x)}. It matched your food restrictions and budget of ₹{state['budget']}. Spice {x['spice_level']}/5. The estimate includes {x['prep_minutes']} min preparation and {x['travel_minutes']} min travel."
    if set(t.replace("-", " ").replace(",", " ").split()) <= set(
        "which what what's tell me who of these the among out one option dish is has will would be arrive gets here best cheapest cheaper fastest faster highest rating rated delivery least expensive lowest price costs less quickest sooner better than other comes first".split()
    ):
        if re.search("cheap|lowest price|least expensive|costs less", t):
            x = min(choices, key=lambda x: x["price"])
            label = "Lowest price"
        elif re.search("fast|quickest|sooner", t):
            x = min(choices, key=lambda x: x["eta_minutes"])
            label = "Fastest"
        elif re.search("rating|rated", t):
            x = max(choices, key=lambda x: x["rating"])
            label = "Highest rating"
        else:
            return
        state["focus"] = x
        field = {
            "Lowest price": "price",
            "Fastest": "eta_minutes",
            "Highest rating": "rating",
        }[label]
        ties = [
            f"Option {i} · {describe(d)}"
            for i, d in enumerate(choices, 1)
            if d[field] == x[field]
        ]
        if len(ties) > 1:
            ties[-1] += " (tie)"
        return label + " · " + " / ".join(ties)


def number(text):
    return {"two": 2, "do": 2, "three": 3, "teen": 3, "chaar": 4, "one": 1, "ek": 1, "four": 4}.get(
        text, int(text) if text.isdigit() else 1
    )


def summary(cart):
    return (
        ", ".join(f"{x['quantity']} × {x['name']}" for x in cart["items"])
        + f" · ₹{cart['total']} · {cart['eta_minutes']} min"
    )


async def respond(message, call, state, emit, *, voice=False):
    started = time.perf_counter()
    t = message.lower().strip().strip("!.? ")
    t = t.rstrip("।").replace("’", "'").replace("i'm allergic", "i am allergic")
    t = re.sub(
        r"^(?:actually|no|wait)[, ]+(?=i want |i would |make it |just |go back to |show )",
        "",
        t,
    )
    t = re.sub(r"^go back to (?!earlier options$)(.+)", r"show \1", t)
    t = re.sub(r"^(?:just|keep it) (one|two|three|four|[1-9])$", r"make it \1", t)
    # A checkout request is a review, never permission to spend.
    if re.fullmatch(
        r"(?:(?:please|can you|could you|yes)[:, ]+)*"
        r"(?:(?:place|submit|confirm|review|show) (?:my |the |this )?order|"
        r"check ?out|order now|place it|order kar do|order place karo|"
        r"how much(?: is (?:it|that|my order|the total))?|"
        r"what(?: is|'s) (?:my |the )?(?:cart |order )?total|show (?:the )?cart)"
        r"(?: now)?(?: please)?", t
    ):
        t = "preview"
    restaurant_reply = await nearby(canonical(corrections(t)), state, call, emit, voice)
    if restaurant_reply is not None:
        return restaurant_reply
    if re.search(r"\b(?:mat|nahi|nahin|don't|dont|do not)\b|मत|नहीं", t) and re.search(
        r"\b(?:bhej|bhejh|bhejo|bhejna|bhijwa)\b|भेज", t
    ):
        state.pop("ticket", None)
        if state.get("phase") == "AWAITING_CONFIRMATION":
            phase(state, "IDLE")
        return "Nothing ordered. Your cart is unchanged. Would you like to browse instead?"
    t = normalize_food(t)
    t = {
        "delete that": "remove it",
        "delete it": "remove it",
        "remove that": "remove it",
        "remove the last one": "remove the last item",
        "remove everything": "clear cart",
        "clear my cart": "clear cart",
        "remove one quantity": "remove one unit",
        "hata do": "remove it",
        "ise hata do": "remove it",
        "हटा दो": "remove it",
        "తీసేయి": "remove it",
        "cart khali karo": "clear cart",
        "undo": "undo that",
    }.get(t, t)
    if "one from " in t:
        rest = ""
    else:
        rest, t = split_shop(t)
    if rest and not t:
        t = "show options"
    t = canonical(corrections(t))
    if voice:
        t = {
            "keep it one": "make it one",
            "keep one": "make it one",
            "start over": "clear cart",
            "start a new order": "clear cart",
            "remove that": "remove previous item",
            "same dish but less spicy": "less spicy",
            "something cheaper": "make it cheaper",
        }.get(t, t)
        if t == "any cost":
            state.pop("cap", None)
            t = "remaining budget"
        t = re.sub(
            r"^(?:increase (?:it|my budget|the budget) to|raise (?:it|my budget) to) ",
            "budget ",
            t,
        )
        if (
            re.fullmatch(r"(?:under|below|within|budget) ₹?\d+", t)
            and state.get("requested")
            and not state.get("ticket")
        ):
            t = "show " + state["requested"] + " " + t

    t = re.sub(r"\b(?:isme|inme|in mein|among them|of those)\s+", "", t)
    t = re.sub(r"^(?:please |can you |could you |genie )+", "", t)
    t = re.sub(r"\b(telugu|anna|bhai)\s+", "", t)
    t = t.replace("do logon ke liye", "for two").replace("do log ke liye", "for two")
    t = (
        t.replace("दिखाओ", "show")
        .replace("చూపించు", "show")
        .replace("तीखा", "spicy")
        .replace("शाकाहारी", "veg")
        .replace("కారం", "spicy")
        .replace("कौन सा सबसे सस्ता है", "cheapest")
    )
    t = re.sub(r"(\d+)\s*(?:रुपये|रुपए|రూపాయలు)?\s*(?:से कम|లోపు|के अंदर)", r"under \1", t)
    if voice:
        t = re.sub(r"\b(?:my |the )?budget (?:is |to )", "budget ", t)
    t = re.sub(r"^(?:find(?! a )|show me|suggest me)\b", "show", t)
    t = (
        re.sub(r"\b(veg|vegetarian) food kavali", r"\1 food show", t)
        if "spicy" not in t
        else t
    )
    t = re.sub(
        r"\b(?:add|choose) (?:the )?(first|second|third) (?:dish|option|one)$",
        r"add \1",
        t,
    )
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = re.sub(r"₹?\s*(\d+)\s*(?:lopala|se kam)", r" under \1", t)
    t = (
        t.replace("koncham takkuva spicy undali", "less spicy")
        .replace("actually remove", "remove")
        .replace("mera usual", "my usual")
    )
    t = {
        "fast ga vachedi edi": "fastest",
        "fast ga vacchedi edi": "fastest",
        "fastest one": "fastest",
        "wahi add karo": "add it",
        "adi cart lo add cheyyi": "add it",
        "add that": "add it",
        "add that dish": "add it",
        "rendu add cheyyi": "add two of that",
        "inka order cheyyaku": "don't order yet",
        "ek item hata do": "remove one unit",
        "show my cart": "view cart",
        "show me my cart": "view cart",
        "सबसे तेज कौन सा है": "fastest",
        "वही जोड़ो": "add it",
        "అదే జోడించు": "add it",
        "sabse sasta kaunsa hai": "cheapest",
        "sabse sasta": "cheapest",
        "सबसे सस्ता कौन सा है": "cheapest",
        "सबसे सस्ता": "cheapest",
        "ఏది తక్కువ ధర": "cheapest",
        "ఏది చౌక": "cheapest",
        "sabse jaldi kaunsa aayega": "fastest",
        "सबसे जल्दी कौन सा आएगा": "fastest",
        "ఏది త్వరగా వస్తుంది": "fastest",
        "teesra add karo": "add third",
        "तीसरा जोड़ो": "add third",
        "మూడోది జోడించు": "add third",
        "abhi order mat karo": "don't order yet",
        "अभी ऑर्डर मत करो": "don't order yet",
        "ఇప్పుడే ఆర్డర్ చేయవద్దు": "don't order yet",
        "keep everything except the dessert": "remove dessert",
        "keep everything except dessert": "remove dessert",
        "same as before but less spicy": "less spicy",
    }.get(t, t)
    browse = bool(
        re.search(
            r"\b(show|compare|list|options|dikhao|suggest|browse|mat karna|don't order|do not order|don’t order|another option|alternatives|highest rating)\b",
            t,
        )
    )
    # Unclear speech should return choices, never an implicit cart addition.
    if t.startswith(("give me ", "i want ", "i would like ")) or (
        voice and not re.search(r"^(?:add |replace |swap |order )", t)
    ):
        browse = True
    automatic = bool(
        re.search(
            r"decide for me|surprise|choose something|choose for me|i.m hungry|i.m tired",
            t,
        )
    )
    if automatic:
        t += " recommend"
    if t.startswith("do ") and "chahiye" in t:
        t = "two " + t[3:]
    t = (
        t.replace("bina moongfali", "no peanuts")
        .replace("peanuts nahi", "no peanuts")
        .replace("moongfali nahi", "no peanuts")
        .replace("kam spicy", "mild")
        .replace("shakahari", "vegetarian")
    )
    t = re.sub(r"(?:₹\s*)?(\d+)\s*(?:rupaye |rs )?ke (?:andar|neeche)", r"under \1", t)
    # Separate explicit prices from quantities before interpreting "for N".
    t = re.sub(r"(?i)\b(?:inr|rs\.?)\s*(\d+)\b", r"₹\1", t)
    t = re.sub(r"(?i)\b(\d+)\s*(?:rupees?|inr|rs|rupaye|रुपये|రూపాయలు)\b", r"₹\1", t)
    if re.search(r"\b(each|per (dish|item|person))\b", t) and re.search(r"\d", t):
        state.pop("ticket", None)
        return "What total budget should I use for the whole cart?"
    limit = re.search(
        r"(under|below|within|budget|up to|₹)\s*₹?\s*(\d+)(?!\d|\s*min)", t
    )
    if (
        limit
        and limit[1] == "₹"
        and state.get("phase") in PHASES
        and resolve(t, state) is not None
    ):
        # A quoted option price identifies an item, it does not reset the cap.
        limit = None
    if limit:
        if voice and re.search(
            r"\d+ (?:and )?(?:[a-z]+ )?(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety) rupees",
            t,
        ):
            state.pop("ticket", None)
            return "Please type the exact budget in rupees before I continue."
        state["cap"] = int(limit[2]) - int(limit[1] in ("under", "below"))
    pending = state.pop("ticket", None)
    plan_choices = state.pop("meal_choices", [])
    chosen_plan = None
    if plan_choices:
        from selection import ORDINALS

        words = re.sub(
            r"^(?:add |take |choose |give me )?(?:the )?(?:plan |option )?", "", t
        )
        words = re.sub(r" (?:one|plan|wala)$", "", words)
        idx = ORDINALS.get(words, len(plan_choices) - 1 if words == "last" else None)
        if idx is None:
            idx = next(
                (i for i, p in enumerate(plan_choices) if words == p["title"].lower()),
                None,
            )
        if idx is not None:
            if idx >= len(plan_choices):
                state["meal_choices"] = plan_choices
                if emit:
                    await emit({"plans": plan_choices})
                return "Which of the displayed plans would you like?"
            chosen_plan = plan_choices[idx]
    if t == "go back" and state.get("undo") and state.get("phase") not in PHASES:
        t = "undo that"
    if t == "cancel this selection":
        if state.get("clarification"):
            t = "go back"
        elif pending and state.get("undo"):
            t = "undo that"
        else:
            for key in ("options", "candidate", "focus", "cart_action"):
                state.pop(key, None)
            phase(state, "IDLE")
            return "Selection cancelled. Nothing ordered."
    if voice and state.get("phase") in PHASES and re.fullmatch(
        r"(?:(?:i would like|i want) )?(?:to )?(?:choose|chose|show me) another(?: one| option)?", t
    ):
        t = "show more"
    navigation = await navigate(t, state, emit, voice)
    if navigation:
        return navigation
    active = state.get("phase") in PHASES
    choice = resolve(t, state) if active else None
    if active and t in ("add to cart", "add to my cart", "add to the cart"):
        rows = state.get("options", [])
        if len(rows) != 1:
            if emit and rows:
                await emit({"shortlist": rows})
            return "Which option should I add? Say its number or tap the dish."
        choice = rows
    if t.startswith("pick ") and not active and not pending:
        return "Please review the latest options before choosing."
    state["intent_ms"] = (time.perf_counter() - started) * 1000
    if choice is not None and active and t in ("yes", "yes please", "haan", "ha"):
        t = "select focused"
    if (
        voice
        and not active
        and not pending
        and t
        in (
            "first",
            "first one",
            "second",
            "second one",
            "third",
            "third one",
            "add it",
            "add this",
            "add that one",
            "yes that one",
        )
    ):
        return "Please ask for options first."
    if (
        voice
        and pending
        and choice is None
        and resolve(t, state) is not None
        and t != "yes"
    ):
        t = "view cart"
    if (
        voice
        and t
        in (
            "add another",
            "add it too",
            "add both",
            "replace it",
            "replace the existing item",
            "replace",
            "replace cart",
        )
        and state.get("candidate")
    ):
        choice = [state["candidate"]]
    if (
        voice
        and active
        and re.search(
            r"\b(?:allergic|allergy|no|without|vegan|vegetarian|jain|avoid|except|nahi|mat)\b",
            t,
        )
        and re.search(r"\b(?:add|first|second|third|one|choose|take)\b", t)
    ):
        return "No change. Please set your food restrictions first and review the matching dishes."
    if (
        active
        and state.get("clarification")
        and choice is None
        and not rest
        and not re.search(
            r"^(?:show|find|actually|remove|clear|undo|i want|give me|search|compare|which|what|cancel|wait|stop|no|go back)\b",
            t,
        )
    ):
        if emit:
            await emit(
                {"shortlist": state["options"], "cart_edit": "cart_action" in state}
            )
        if len(state["options"]) == 1:
            return "Do you mean " + state["options"][0]["name"] + "?"
        return clarify(state["options"])
    # A misheard verb may identify a dish, but cannot authorize adding it.
    heard_name = voice and re.search(r"\blike to (?:say|save) ", t)
    if choice and len(choice) == 1 and heard_name:
        state["options"] = choice
        state["clarification"] = [choice[0]["id"]]
        phase(state, "AWAITING_CLARIFICATION")
        state.pop("focus", None)
        if emit:
            await emit({"shortlist": choice})
        return "Did you mean " + choice[0]["name"] + "? Say add it or tap the dish."
    if choice is not None and len(choice) != 1:
        if choice:
            state["options"] = choice
            state["clarification"] = [d["id"] for d in choice]
        phase(state, "AWAITING_CLARIFICATION")
        state.pop("focus", None)
        if emit:
            await emit(
                {"shortlist": state["options"], "cart_edit": "cart_action" in state}
            )
        return clarify(choice)
    if (
        voice
        and re.search(r"\b(?:not|no|don't|never|dont|without|nahi|mat)\b", t)
        and re.search(r"\b(?:first|second|third|option|that|it)\b", t)
    ):
        return "Nothing ordered. Your cart is unchanged. Which option do you want?"

    if (
        voice
        and re.search(
            r"\b(?:never|do not|don't|dont) (?:add|order|place|buy|checkout|confirm|remove|replace|cancel)\b",
            t,
        )
        and not re.search(r"\b(?:show|list|options)\b", t)
    ):
        return "Nothing ordered. Your cart is unchanged. Review it again when ready."
    if t in (
        "don't order yet",
        "don’t order yet",
        "do not order yet",
        "hold off",
        "order mat karo",
    ):
        return "Nothing ordered. Your cart is unchanged. Review it again when ready."
    if re.match(
        r"^(?:haan|yes|confirm|ha)[, ]+.*(?:lekin|but|change|remove|except|wait|nahi|mat karo|instead)",
        t,
    ) or t in ("maybe", "cancel that"):
        return "No order placed. What would you like to change?"
    old_focus = state.get("focus")
    answer = None if choice is not None else compare(t, state)
    if answer:
        if old_focus and state.get("focus") != old_focus:
            state["prior_focus"] = old_focus
        if voice and emit:
            # Keep displayed ordering for ordinal references after comparisons.
            await emit(
                {
                    "shortlist": state["options"],
                    "focus_id": (state.get("focus") or {}).get("id"),
                }
            )
        return answer
    elsewhere = bool(re.search(r"(another|different) restaurant", t))
    if elsewhere:
        browse = True
        t = re.sub(r"(?:from )?(?:another|different) restaurant", " alternatives", t)
    if t in (
        "not yet",
        "wait",
        "cancel preview",
        "don’t place the order",
        "don't place the order",
        "order mat karna",
        "do not place the order",
    ) or re.match(r"^(yes|confirm|haan)[, ]+(but|change|remove|wait|except|if)", t):
        return "No order placed. Which change should I make?"
    if t in (
        "make it cheaper",
        "make it faster",
        "choose another",
        "something different today",
        "show similar options",
        "find a cheaper alternative",
    ):
        browse = True
        t += " recommend"

    async def preview(cart, previous=""):
        if not cart["items"]:
            return "Your cart is empty."
        active = state.get("filters", {})
        if cart["total"] > state.get("cap", 100000) or any(
            not safe(
                x, active.get("diet", "nonveg"), active.get("exclude_allergens", [])
            )
            or (active.get("veg") and x["veg_type"] != "veg")
            or x["eta_minutes"] > active.get("max_eta", 100000)
            for x in cart["items"]
        ):
            return (
                "Your cart conflicts with the latest request. Clear it and start again?"
            )
        q = await call(
            "preview_order",
            revision=cart["revision"],
            previous_confirmation_id=previous,
        )
        state["ticket"] = q
        phase(state, "AWAITING_CONFIRMATION")
        note = (
            "Above ₹2,000. Say yes to review once more."
            if q["requires_second_confirmation"]
            else "Say yes to place this order."
        )
        if voice:
            note = (
                "Review again above ₹2,000."
                if q["requires_second_confirmation"]
                else "Use the current voice preview to approve."
            )
        return f"{q['items'][0]['restaurant']} · {summary(q)} estimated · {q['address']}, {q['city']} ({q['location_basis']}). {note}"

    if t in ("yes", "yes please", "confirm", "haan", "ha", "yes place it"):
        if not pending:
            return "Which cart should I confirm? Ask for a preview first."
        if pending["requires_second_confirmation"]:
            return await preview(pending, pending["confirmation_id"])
        o = await call("place_order", confirmation_id=pending["confirmation_id"])
        turns = state.get("_turns", [])
        state.clear()
        state["_turns"] = turns
        state["selected"] = o["cart"]["items"]
        phase(state, "ORDER_PLACED")
        return "Order placed · " + o["order_id"] + " · " + summary(o["cart"])
    if t in ("no", "nahi", "stop"):
        return "No order placed. You can edit your cart."
    if t.startswith("cancel") and t not in (
        "cancel order",
        "cancel my order",
        "cancel latest order",
        "cancel my latest order",
    ):
        return "Do you mean your latest placed order? Say ‘cancel order’ to cancel it."
    if t.startswith(("track", "where is", "cancel", "status")):
        o = await call("track_order")
        phase(state, "TRACKING_ORDER")
        if t.startswith("cancel"):
            o = await call("cancel_order", order_id=o["order_id"])
        return o["order_id"] + " · " + o["status"]
    cart = await call("view_cart")
    state["revision"] = cart["revision"]
    if t == "preview" and not cart["items"] and active and state.get("options"):
        if emit:
            await emit({"shortlist": state["options"]})
        return "Nothing is in your cart yet. Which option should I add?"
    if pending and t in ("add to cart", "add to my cart", "add to the cart"):
        return await preview(cart)
    if pending and t.startswith("pick ") and not active:
        return await preview(cart)
    if choice and state.get("list_revision", cart["revision"]) != cart["revision"]:
        if pending and t.startswith("pick "):
            return await preview(cart)
        phase(state, "IDLE")
        state.pop("candidate", None)
        state.pop("options", None)
        return "Your cart changed. Review it before selecting again."
    if (
        state.get("selected")
        and not cart["items"]
        and state.get("focus") in state["selected"]
    ):
        state.pop("focus", None)
    state["selected"] = cart["items"]
    state["budget"] = min(cart["budget"], state.get("cap", 100000))
    if t in (
        "keep the same budget",
        "same budget",
        "what is my remaining budget",
        "what's my remaining budget",
        "how much is left",
        "remaining budget",
    ):
        return f"Your limit is ₹{state['budget']}. ₹{max(0, state['budget'] - cart['total'])} left after the current cart."
    if t in (
        "how long will it take",
        "how long",
        "what's the eta",
        "when will it arrive",
    ):
        eta = cart["eta_minutes"] or (state.get("focus") or {}).get("eta_minutes")
        if eta:
            return f"About {eta} minutes including preparation and travel."
        if state.get("options"):
            return " / ".join(
                f"{x['name']} · {x['eta_minutes']} min" for x in state["options"]
            )
        return "Which dish would you like a delivery estimate for?"
    if not choice and (
        "complete meal" in t
        or "combo" in t
        or "meal plan" in t
        or re.search(r"dinner for (two|three|four|\d+)", t)
    ):
        from experience import plans_for_chat

        for key in (
            "clarification",
            "options",
            "focus",
            "candidate",
            "results",
            "cart_action",
            "requested",
        ):
            state.pop(key, None)
        phase(state, "IDLE")
        requested = entity(t)
        problem = conflict(t, state.get("_profile"))
        if problem:
            return problem
        cuisine = next(
            (r["cuisine"] for r in R.values() if r["cuisine"].lower() in t), ""
        )
        missing = unknown(t, requested, cuisine, rest)
        if missing:
            return f"I couldn’t find {missing} for that meal. Pick another dish?"
        plans = plans_for_chat(t, state, requested, rest)
        if plans:
            state.update(meal_choices=plans, list_revision=cart["revision"])
            phase(state, "AWAITING_SELECTION")
        if emit:
            await emit({"plans": plans})
        return (
            "One dish unit per person is an estimate. Select a plan to add it."
            if plans
            else "No meal plan fits. Would you change your budget or delivery deadline?"
        )
    lines = cart["items"]

    if voice and t == "add two of that" and not state.get("focus") and not lines:
        return "Which dish should I add two of?"
    if t in ("something nice", "anything", "something", "food", "order food"):
        return "Which dish or cuisine would you like?"
    if limit and t.startswith(("keep ", "budget ", "set budget", "change budget")):
        if cart["total"] > state["cap"]:
            return "Your cart exceeds this limit. Which item should I remove?"
        return f"I’ll keep the cart within ₹{min(cart['budget'], state['cap'])}. What would you like?"

    async def edit(**kwargs):
        mode = kwargs.get("mode", "add")
        if mode != "clear":
            candidate = {x["id"]: x["quantity"] for x in lines}
            if mode == "replace":
                candidate.pop(kwargs["replace_id"], None)
            if kwargs.get("replace_cart"):
                candidate = kwargs["items"]
            else:
                key = kwargs["dish_id"]
                candidate[key] = kwargs.get("quantity", 1) + (
                    0 if mode == "set" else candidate.get(key, 0)
                )
            active = state.get("filters", {})
            if sum(D[k]["price"] * n for k, n in candidate.items()) > state.get(
                "cap", 100000
            ):
                return "That exceeds your requested budget. Choose fewer servings?"
            for k, n in candidate.items():
                if n and (
                    not safe(
                        D[k],
                        active.get("diet", "nonveg"),
                        active.get("exclude_allergens", []),
                    )
                    or active.get("veg")
                    and D[k]["veg_type"] != "veg"
                ):
                    return "This dish conflicts with your food restrictions. Try another dish?"
            kwargs["max_eta"] = active.get("max_eta")

        phase(state, "UPDATING_CART")
        result = await call("add_to_cart", revision=cart["revision"], **kwargs)
        state["undo"] = {
            "revision": result["revision"],
            "items": {x["id"]: x["quantity"] for x in lines},
        }
        state["previous_selection"] = state.get("focus")
        if state.get("results"):
            state["list_revision"] = result["revision"]
        for key in ("cart_action", "clarification"):
            state.pop(key, None)
        state["revision"] = result["revision"]
        state.pop("candidate", None)
        phase(state, "IDLE")
        state["selected"] = result["items"]
        state["focus"] = next(
            (d for d in result["items"] if d["id"] == kwargs.get("dish_id")), None
        )
        return await preview(result)

    async def replace_lines(items):
        if not items:
            return await edit(mode="clear", dish_id="")
        return await edit(dish_id="", items=items, replace_cart=True)

    if chosen_plan:
        if state["list_revision"] != cart["revision"] or lines:
            return "Your cart already has items or has changed. Review it before adding a meal."
        return await replace_lines(
            {d["id"]: d["quantity"] for d in chosen_plan["items"]}
        )
    if t == "undo that":
        undo = state.pop("undo", None)
        if not undo or undo["revision"] != cart["revision"]:
            return "There is no recent cart change to undo."
        result = await replace_lines(undo["items"])
        state.pop("undo", None)
        return result
    operation = state.pop("cart_action", None)
    if choice and operation is not None:
        item = next((x for x in lines if x["id"] == choice[0]["id"]), None)
        if not item:
            return "Your cart changed. Please check it again."
        return await edit(
            mode="set",
            dish_id=item["id"],
            quantity=item["quantity"] - 1
            if operation == "decrement"
            else item["quantity"] * 2
            if operation == "double"
            else operation,
        )

    async def which(items, operation):
        if not items:
            return (
                "Your cart is empty." if not lines else "No matching item in your cart."
            )
        state.update(
            cart_action=operation,
            options=items,
            clarification=[d["id"] for d in items],
            list_revision=cart["revision"],
        )
        state.pop("focus", None)
        phase(state, "AWAITING_CLARIFICATION")
        if emit:
            await emit({"shortlist": items, "cart_edit": True})
        return "Which cart item? " + " or ".join(
            f"{i}. {x['name']}" for i, x in enumerate(items, 1)
        )

    focused = next(
        (x for x in lines if x["id"] == (state.get("focus") or {}).get("id")), None
    )
    target = lines[0] if len(lines) == 1 else focused
    if t in ("remove it", "remove this", "remove one unit", "remove one"):
        op = 0 if t in ("remove it", "remove this") else "decrement"
        if not target:
            return await which(lines, op)
        return await edit(
            mode="set",
            dish_id=target["id"],
            quantity=target["quantity"] - 1 if op else 0,
        )
    if t.startswith("keep only "):
        key = t[10:].removeprefix("the ")
        keep = {
            d["id"]: d["quantity"] for d in lines if key and key in d["name"].lower()
        }
        if not keep:
            return "I couldn’t find that dish in your cart. Nothing changed."
        return await replace_lines(keep)
    if choice:
        d = choice[0]
        units = state.get("option_units", 1)
        if (
            lines
            and t
            not in (
                "add another",
                "add it too",
                "add both",
                "replace it",
                "replace the existing item",
                "replace",
                "replace cart",
            )
            and not t.startswith("add ")
        ):
            state.pop("clarification", None)
            state["candidate"] = d
            phase(state, "AWAITING_CLARIFICATION")
            return f"You have {lines[0]['name']} in your cart. Replace it with {d['name']} or add another item?"
        change = {}
        if t.startswith("replace"):
            if len(lines) != 1:
                return "Which cart item should I replace?"
            change = dict(mode="replace", replace_id=lines[0]["id"])
        result = await edit(dish_id=d["id"], quantity=units, **change)
        if state.get("ticket") and emit:
            await emit({"options": [d], "selected_id": d["id"]})
        return result
    if t.startswith("pick "):
        return "Please review the current options first."
    if t in (
        "remove one unit",
        "remove the previous item",
        "remove previous item",
        "remove the second item",
        "remove second item",
        "remove first item",
        "remove third item",
        "remove the third item",
        "remove the first item",
        "remove the last item",
    ):
        index = 2 if "third" in t else 1 if "second" in t else 0 if "first" in t else -1
        if not lines or index >= len(lines):
            return "That item is not in your cart."
        target = lines[index]
        if "previous" in t and state.get("focus"):
            target = next((x for x in lines if x["id"] == state["focus"]["id"]), target)
        return await edit(
            dish_id=target["id"],
            mode="set",
            quantity=target["quantity"] - 1 if t == "remove one unit" else 0,
        )
    if t == "add two of that":
        x = state.get("focus") or (lines[0] if len(lines) == 1 else None)
        if not x:
            return "Which dish should I add two of?"
        return await edit(dish_id=x["id"], quantity=2)
    if t in ("clear", "clear cart", "empty cart"):
        turns = state.get("_turns", [])
        restrictions = {
            k: v
            for k, v in state.get("filters", {}).items()
            if k in ("diet", "veg", "exclude_allergens")
        }
        state.clear()
        state["filters"] = restrictions
        state["_turns"] = turns
        return await edit(mode="clear", dish_id="")
    quantity_edit = re.fullmatch(r"set (d[0-9]{4}) (\d{1,2})", t)
    if quantity_edit:
        key = quantity_edit[1].upper()
        x = next((x for x in lines if x["id"] == key), None)
        if x is None:
            return "Which cart item should I update?"
        units = int(quantity_edit[2])
        if cart["total"] + (units - x["quantity"]) * x["price"] > state.get(
            "cap", 100000
        ):
            return "That exceeds your requested budget. Choose fewer servings?"
        return await edit(dish_id=key, mode="set", quantity=units)
    selected = re.fullmatch(r"add (d[0-9]{4})", t)
    if selected and selected[1].upper() in D:
        item = D[selected[1].upper()]
        active = state.get("filters", {})
        if (
            item["price"] + cart["total"] > state.get("cap", 100000)
            or not safe(
                item, active.get("diet", "nonveg"), active.get("exclude_allergens", [])
            )
            or active.get("veg")
            and item["veg_type"] != "veg"
        ):
            return "That conflicts with your latest request. Clear the cart to start again."
        return await edit(dish_id=item["id"])
    if t.startswith("keep the first") and "replace" in t:
        if len(lines) < 2:
            return "Which other item should I replace?"
        return "What would you like in place of the other items?"
    if "last friday" in t:
        return "I need the specific meal. Which dish from your order history should I compare?"
    if (
        active
        and state.get("options")
        and (
            re.fullmatch(
                r"(add |choose |get |take )?(the )?(first|second|third|cheaper|cheapest|fastest|highest rated)( one| dish| option)?",
                t,
            )
            or t == "highest rating"
        )
    ):
        options = state["options"]
        idx = 1 if "second" in t else 2 if "third" in t else 0
        if idx >= len(options):
            return "Which available option would you like?"
        x = options[idx]
        if "cheap" in t:
            x = min(options, key=lambda i: i["price"])
        if "fast" in t:
            x = min(options, key=lambda i: i["eta_minutes"])
        if "highest" in t:
            x = max(options, key=lambda i: i["rating"])
        if not t.startswith(("add", "choose", "get", "take")):
            state["focus"] = x
            if emit:
                await emit({"options": [x], "focused": True})
            return f"{x['name']} · ₹{x['price']} · ★ {x['rating']}. Add this dish?"
        return await edit(dish_id=x["id"], quantity=state.get("option_units", 1))
    if t in ("add this", "add this one", "add that one", "add it"):
        if not active:
            return "Please choose from a current list first."
        if state.get("focus"):
            return await edit(
                dish_id=state["focus"]["id"], quantity=state.get("option_units", 1)
            )
        if len(state.get("options", [])) != 1:
            return "Which option should I add?"
        return await edit(dish_id=state["options"][0]["id"])
    if (
        ("usual" in t or "reorder" in t)
        and "taste" in state
        and not state["taste"].get("recent")
    ):
        return "No remembered meal yet. Which dish would you like?"
    if "usual" in t or "reorder" in t:
        prior = state.get("taste", {}).get("recent", [])
        if prior and not lines:
            items = {x["id"]: x["quantity"] for x in prior[0]["items"]}
            if sum(D[k]["price"] * n for k, n in items.items()) > state.get(
                "cap", cart["budget"]
            ):
                return "Your previous meal exceeds this budget. Would you like a cheaper option?"
            active = state.get("filters", {})
            if any(
                not safe(
                    D[k],
                    active.get("diet", "nonveg"),
                    active.get("exclude_allergens", []),
                )
                or active.get("veg")
                and D[k]["veg_type"] != "veg"
                for k in items
            ):
                return "That meal conflicts with your latest preferences. Try another dish?"
            result = await call(
                "add_to_cart",
                dish_id="",
                items=items,
                revision=cart["revision"],
                max_eta=active.get("max_eta"),
            )
            return await preview(result)
        try:
            o = await call("track_order")
        except ValueError:
            return "No previous order found. Which dish would you like?"
        if lines or len(o["cart"]["items"]) != 1 or o["status"] == "CANCELLED":
            return "Which dish should I add from your last order?"
        x = o["cart"]["items"][0]
        return await edit(dish_id=x["id"], quantity=x["quantity"])
    if t in (
        "cart",
        "checkout",
        "preview",
        "view cart",
        "preview order",
        "place order",
    ):
        return await preview(cart)
    if t in (
        "make it less spicy",
        "less spicy",
        "replace it with something cheaper",
        "replace it with a cheaper option",
        "swap it for something cheaper",
        "replace with something cheaper",
        "replace it with something less spicy",
    ):
        current = (
            ([target] if target else lines)
            or state.get("selected")
            or (
                [state["focus"]] if state.get("focus") else state.get("options", [])[:1]
            )
        )
        if len(current) != 1:
            return "Which dish should I change?"
        x = current[0]
        f = dict(state.get("filters", {}))
        cheaper = "cheap" in t
        maximum = state["budget"] // x.get("quantity", 1)
        if cheaper:
            maximum = min(maximum, x["price"] - 1)
        else:
            f.update(min_spice=0, max_spice=x["spice_level"] - 1)
        if maximum < 1 or f.get("max_spice", 5) < 0:
            return "No matching replacement fits. Your cart is unchanged."
        same = state.get("requested", "")
        if same not in x["name"].lower():
            same = ""
        if not same and "same dish" in message.lower():
            same = x["name"].lower().split(" (")[0]
        result = await call(
            "search_restaurants", query=same, max_price=maximum, limit=100, **f
        )
        if same:
            result["dishes"] = [
                d for d in result["dishes"] if same.lower() in d["name"].lower()
            ]
        hits = [d for d in result["dishes"] if d["id"] != x["id"]]
        if not hits:
            return "No matching replacement fits. Your cart is unchanged. Would you like to review the price or spice limit?"
        hits.sort(
            key=lambda d: (
                d["restaurant_id"] != x["restaurant_id"],
                d["price"] if cheaper else -d["rating"],
            )
        )
        state.update(
            results=hits,
            page=0,
            options=hits[:3],
            focus=hits[0],
            filters=f,
            list_revision=cart["revision"],
        )
        phase(state, "AWAITING_SELECTION")
        if lines and t.startswith(("replace", "swap")):
            return await edit(
                mode="replace",
                replace_id=x["id"],
                dish_id=hits[0]["id"],
                quantity=x["quantity"],
            )
        if emit:
            if voice:
                state["focus"] = min(hits[:3], key=lambda d: d["eta_minutes"])
            await emit({"options": hits[:3]})
        return (
            ("Cheaper" if cheaper else "Milder")
            + " options within your budget. Your cart is unchanged. Which one should I add?"
        )
    if t.startswith("remove"):
        if "dessert" in t:
            from experience import course

            chosen = [x for x in lines if course(x) == "dessert"]
            if not chosen:
                return "There is no dessert in your cart. Nothing changed."
            if len(chosen) != 1:
                return "Which dish should I remove?"
            return await edit(mode="set", dish_id=chosen[0]["id"], quantity=0)
        match = [
            x
            for x in lines
            if x["id"].lower() in t
            or any(w in x["name"].lower().split() for w in t.split()[1:])
        ]
        if len(match) != 1:
            return await which(match or lines, 0)
        return await edit(mode="set", dish_id=match[0]["id"], quantity=0)
    qty = re.search(
        r"\b(?:make it |for |order |get me |add |^)(one|two|three|four|ek|do|teen|chaar|\d+)\b(?!\s*(?:min|hour))",
        t,
    )
    n = number(qty[1]) if qty else 1
    if t.startswith(("make it", "double")):
        if not target:
            if not lines:
                return "Which dish should I change the quantity of?"
            return await which(lines, n if qty else "double")
        if not qty and not t.startswith("double"):
            return "How many servings would you like?"
        x = target
        if t.startswith("double"):
            n = x["quantity"] * 2
        if voice and n * x["price"] > state["budget"]:
            phase(state, "AWAITING_CLARIFICATION")
            state.pop("options", None)
            return f"{n} would cost ₹{n * x['price']}. Your limit is ₹{state['budget']}. Keep {x['quantity']} or change the budget?"
        if voice and n == x["quantity"]:
            return await preview(cart)
        if n * x["price"] > state["budget"]:
            return "That exceeds your requested limit. What quantity would you like?"
        return await edit(dish_id=x["id"], mode="set", quantity=n)
    if not 1 <= n <= 99:
        return "How many servings between 1 and 99 would you like?"
    swap = t.startswith(("swap", "replace", "less spicy"))
    old = None
    if swap:
        targets = (
            lines
            if len(lines) <= 1
            else [
                x
                for x in lines
                if any(
                    w in x["name"].lower().split() for w in t.split(" for ")[0].split()
                )
            ]
        )
        if "second item" in t:
            targets = lines[1:2]
        if "first item" in t:
            targets = lines[:1]
        if len(targets) != 1:
            return "Which cart item should I swap?"
        old = targets[0]
        n = old["quantity"]
        t = re.split(" for | with ", t)[-1]
    context = {k: state[k] for k in ("cap", "filters") if k in state}
    from planner import Intent

    grounded = entity(t)
    plan = (
        Intent()
        if (
            elsewhere
            or (browse and (grounded or rest))
            or automatic
            and t in ("surprise me recommend", "decide for me recommend")
            or t
            in (
                "show similar options recommend",
                "make it cheaper recommend",
                "make it faster recommend",
            )
        )
        else await extract(
            (f"Previous constraints {context}. Latest request: " if context else "")
            + t,
            emit,
        )
    )
    if not qty and not old:
        n = plan.servings
    filters = dict(state.get("filters", {}))
    if plan.minutes and re.search(r"min|hour|arriv|time|जल्दी|నిమిష", t):
        filters["max_eta"] = min(filters.get("max_eta", 300), plan.minutes)
    if plan.diet != "any" and "diet" not in filters:
        filters["diet"] = plan.diet
    if plan.exclude:
        filters["exclude_allergens"] = normalize(
            filters.get("exclude_allergens", []) + plan.exclude
        )
    if plan.spice == "hot":
        filters.update(min_spice=4, max_spice=5)
    elif plan.spice == "mild":
        filters.update(min_spice=0, max_spice=2)
    if "less spicy" in t:
        filters.update(min_spice=0, max_spice=old["spice_level"] - 1 if old else 2)
    elif re.search(r"not spicy|mild|kam teekha", t):
        filters.update(min_spice=0, max_spice=2)
    elif re.search("spicy|teekha|tikha", t):
        filters.update(min_spice=4, max_spice=5)
    if "jain" in t:
        filters["diet"] = "jain"
    elif re.search(r"(?<!non )(?<!non-)\bveg(etarian)?\b", t):
        filters["veg"] = True
    for a in (
        "peanut",
        "tree nut",
        "shellfish",
        "dairy",
        "egg",
        "gluten",
        "soy",
        "nuts",
        "milk",
    ):
        if re.search(
            r"(no |without |avoid |allergic to )" + a + r"|" + a + r"[- ]free", t
        ):
            filters["exclude_allergens"] = normalize(
                filters.get("exclude_allergens", []) + [a]
            )
    eta = re.search(r"(\d+)\s*min", t)
    if eta:
        filters["max_eta"] = int(eta[1])
    price = re.search(
        r"(under|below|within|budget|up to|₹)\s*₹?\s*(\d+)(?!\d|\s*min)", t
    )
    if price:
        state["cap"] = int(price[2]) - int(price[1] in ("under", "below"))
    elif plan.cap and re.search(
        r"₹|\b(?:rs|inr|rupees?|budget|cost|price|rupaye|spend|kharcha|paise)\b|रुपये|రూపాయ",
        t,
    ):
        state["cap"] = min(state.get("cap", 100000), plan.cap)
    cap = min(cart["budget"], state.get("cap", 100000))
    state["filters"] = filters
    if re.fullmatch(r"(?:i am )?allergic to [a-z ]+", t) and filters.get(
        "exclude_allergens"
    ):
        return (
            "I’ll exclude "
            + ", ".join(filters["exclude_allergens"])
            + " in this conversation. Kitchen cross-contact is unknown. What would you like?"
        )

    cuisine = next(
        (
            x
            for x in sorted({r["cuisine"] for r in R.values()})
            if x.lower().rstrip("s") in t
        ),
        "",
    )
    if "from " in t and not rest:
        return "I couldn’t match that restaurant. What is its exact name?"
    query = grounded
    if cuisine == "Desserts":
        filters.setdefault("min_spice", 0)
    if t.startswith("show") and "sweet" in t and not query:
        cuisine = "Desserts"
    problem = conflict(t, state.get("_profile"))
    missing = (
        unknown(t, query, cuisine, rest)
        if not automatic and not swap and not elsewhere
        else ""
    )
    if missing or (problem and not query):
        for key in (
            "options",
            "focus",
            "results",
            "clarification",
            "candidate",
            "cart_action",
            "requested",
        ):
            state.pop(key, None)
        phase(state, "IDLE")
        return (
            problem
            or f"I couldn’t find {missing} in the catalogue. Would you like to explore another dish?"
        )
    if not query and not cuisine and not rest and not swap:
        broad = re.search(
            r"\b(lunch|dinner|breakfast|jain|spicy|mild|vegetarian|teekha|tikha)\b", t
        )
        if plan.clarify and not broad and not browse and not automatic:
            if voice and state.get("options"):
                phase(state, "AWAITING_CLARIFICATION")
                return "Which option did you mean? Say its number or dish name."
            return "What dish or cuisine sounds good to you?"
        # A model may echo broad preferences as a literal dish name.
        # Keep explicit dish words and apply restrictions via typed filters.
        query = re.sub(
            r"\b(?:a|an|any|some|something|spicy|hot|mild|veg|vegetarian|jain|food|meal|dish|option|lunch|breakfast|dinner|item|teekha|khana)\b",
            " ",
            plan.query.lower(),
        )
        query = " ".join(query.split())
        cuisine = plan.cuisine
        if broad and (plan.clarify or query not in t):
            query = ""
            if cuisine.lower() not in t:
                cuisine = ""
    if (
        browse
        and not any(
            x in t
            for x in (
                "rice",
                "biryani",
                "dosa",
                "chicken",
                "paneer",
                "fish",
                "noodles",
                "thali",
                "prawn",
                "salad",
                "roll",
                "idli",
                "paratha",
            )
        )
        and not rest
        and not cuisine
        and query not in t
    ):
        query = ""
    if automatic or (browse and not query in t):
        if query not in t:
            query = ""
        if cuisine.lower() not in t:
            cuisine = ""
    if not (
        browse
        or rest
        or cuisine
        or query
        or swap
        or re.search(
            "lunch|dinner|breakfast|jain|spicy|teekha|tikha|mild|vegetarian|recommend|surprise|healthy",
            t,
        )
    ):
        return "What dish or cuisine sounds good to you?"
    available = (
        cap
        - (0 if browse else cart["total"])
        + (old["quantity"] * old["price"] if old else 0)
    )
    if lines and not browse and (not old or len(lines) > 1):
        rest = rest or lines[0]["restaurant_id"]
    if elsewhere and state.get("search"):
        query, cuisine = state["search"]
    state["budget"] = cap
    state["option_units"] = n
    state["search"] = (query, cuisine)
    state["requested"] = query
    state["list_revision"] = cart["revision"]
    state.pop("candidate", None)
    phase(state, "SEARCHING")
    excluded = (
        {x["restaurant_id"] for x in (lines or state.get("options", [])[:1])}
        if elsewhere
        else set()
    )
    state.pop("focus", None)
    result = await call(
        "search_restaurants",
        query=query,
        cuisine=cuisine,
        restaurant_id=rest,
        max_price=available // n,
        limit=100 if elsewhere or browse or query else 30 if automatic else 4,
        **filters,
    )
    # The MCP query spans restaurant and dish names. A restaurant called
    # Dosa House must not make a dessert count as a dosa.
    if query and any(query.casefold() in name for name in DISH_NAMES):
        result["dishes"] = [
            d for d in result["dishes"] if query.casefold() in d["name"].casefold()
        ]
    if elsewhere:
        result["dishes"] = [
            d for d in result["dishes"] if d["restaurant_id"] not in excluded
        ]
        if not result["dishes"]:
            return "No other restaurant matches those constraints. Would you like to try another dish?"
    if problem or not result["dishes"]:
        phase(state, "IDLE")
        for key in (
            "options",
            "focus",
            "results",
            "clarification",
            "candidate",
            "cart_action",
        ):
            state.pop(key, None)
        if (
            not state.get("_profile")
            and not browse
            and not voice
            and (query or cuisine or rest)
            and available >= n
        ):
            # Legacy direct callers can inspect compatible alternatives. Do not publish or select them.
            fallback = await call(
                "search_restaurants", max_price=available // n, limit=3, **filters
            )
            state["options"] = fallback["dishes"]
        if problem:
            return problem
        reason = unavailable(
            state.get("_profile"), query, cuisine, rest, filters, available // n, n
        )
        if n > 1:
            policy = " Orders above ₹2,000 need two approvals." if n >= 5 else ""
            return f"{reason.split('. Would')[0]}. Your ₹{cap} budget allows ₹{max(0, available) // n} each for {n} items.{policy} Would you like fewer items or another dish?"
        return reason
    hits = result["dishes"]
    if query:
        hits.sort(
            key=lambda d: (
                d["name"].casefold() != query,
                d["name"].casefold().split(" (")[0] != query,
                -d["rating"],
                d["eta_minutes"],
                d["price"],
            )
        )
    if automatic:
        taste = state.get("taste", {})

        def score(x):
            return (
                x["rating"]
                + 0.5 * (x["id"] in taste.get("favorites", []))
                + 0.35 * (R[x["restaurant_id"]]["cuisine"] in taste.get("cuisines", []))
                + 0.2 * (x["restaurant_id"] in taste.get("frequent", []))
                - 0.1 * abs(x["spice_level"] - (taste.get("spice") or x["spice_level"]))
                - x["eta_minutes"] * 0.007
            )

        hits.sort(key=score, reverse=True)
    if browse:
        if "cheaper" in t and not lines and state.get("options"):
            hits = [
                d
                for d in hits
                if d["price"] < min(i["price"] for i in state["options"])
            ]
        if "cheaper" in t and lines:
            hits = [x for x in hits if x["price"] < min(i["price"] for i in lines)]
        if "faster" in t and lines:
            hits = [x for x in hits if x["eta_minutes"] < cart["eta_minutes"]]
        if "another" in t or "different" in t:
            hits = [
                x
                for x in hits
                if x["id"] not in {i["id"] for i in lines + state.get("options", [])}
            ]
        if not hits:
            phase(state, "AWAITING_SELECTION")
            return (
                "No matching alternative fits. Which flexible limit would you change?"
            )
        choices = (
            [
                min(hits, key=lambda x: x["price"]),
                min(hits, key=lambda x: x["eta_minutes"]),
                hits[0],
            ]
            if "compare" in t
            else hits[:3]
        )
        ranked = list({x["id"]: x for x in choices + hits}.values())
        distinct = {}
        for d in ranked:
            distinct.setdefault(d["name"].split(" (")[0], d)
        ordered = list(distinct.values()) if len(distinct) >= 3 else []
        seen = {(x["name"], x["restaurant_id"], x["price"]) for x in ordered}
        for x in ranked:
            key = (x["name"], x["restaurant_id"], x["price"])
            if key not in seen:
                ordered.append(x)
                seen.add(key)
        state.update(results=ordered, page=0)
        view(state, ordered[:3], voice)
        phase(state, "SHOWING_OPTIONS")
        if voice:
            state["focus"] = min(state["options"], key=lambda d: d["eta_minutes"])
        if emit:
            await emit({"options": state["options"]})
        state["option_units"] = n
        phase(state, "AWAITING_SELECTION")
        return "Here are eligible options. Your cart is unchanged. Which dish would you like?"
    x = hits[0]
    state["options"] = hits[:3]
    if emit:
        await emit(
            {
                "choice": {
                    "name": x["name"],
                    "rating": x["rating"],
                    "travel": x["travel_minutes"],
                    "prep": x["prep_minutes"],
                    "spice": x["spice_level"],
                }
            }
        )
    answer = await edit(
        dish_id=x["id"],
        quantity=n,
        mode="replace" if old else "add",
        replace_id=old["id"] if old else "",
    )
    if automatic:
        reason = (
            "a favourite"
            if x["id"] in taste.get("favorites", [])
            else "a cuisine you like"
            if R[x["restaurant_id"]]["cuisine"] in taste.get("cuisines", [])
            else "a match for your limits"
        )
        return (
            f"I picked {x['name']} because it’s {reason} (★ {x['rating']}). " + answer
        )
    return answer
