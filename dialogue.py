"""Bounded views of the last validated search and catalogue-based failure explanations."""

import re
from commerce import D, R, safe

BASES = {d["name"].lower().split(" (")[0] for d in D.values()}
TERMS = sorted(
    BASES
    | {"chicken biryani", "fried rice", "veg biryani", "masala dosa"}
    | {word for name in BASES for word in name.split() if len(word) > 2}
    - set("veg masala dum butter large regular special combo fry grilled".split()),
    key=lambda w: (-len(w), w),
)
ALIASES = {
    **dict.fromkeys(("meetha", "mitha", "meethi", "mithai", "mithaiyan", "मीठा", "मिठाई"), "desserts"),
    "चाहिए": "chahiye",
    "जैन": "jain",
    "कुछ": "kuch",
    "dosas": "dosa",
    "idly": "idli",
    "idlis": "idli",
    "biriyani": "biryani",
    "birianis": "biryani",
    "biryanis": "biryani",
    "biryanee": "biryani",
    "panir": "paneer",
    "panner": "paneer",
    "gulaab": "gulab",
    "ras malai": "rasmalai",
    "chhole": "chole",
    "golgappa": "pani puri",
    "gol gappe": "pani puri",
    "veg biryani": "veg dum biryani",
    "पिज्जा": "pizza",
    "పిజ్జా": "pizza",
    "बर्गर": "burger",
    "బర్గర్": "burger",
    "चिकन": "chicken",
    "చికెన్": "chicken",
    "इडली": "idli",
    "ఇడ్లీ": "idli",
}
UNLISTED = re.compile(
    r"\b(?:pizzas?|burgers?|fries|pasta|sushi|sandwich(?:es)?|mom[o]s?|chutney|raita|beverages?|drinks?|juice|coffee|tea|chai|lassi|milkshake|soda|cola|water|naan|roti|ice cream|tacos?|ramen|shawarma|wraps?|samosas?|cake|steak|waffles?|donuts?|smoothie|burrito|uttapam|pancakes?)\b"
)
GENERIC = set(
    "kuch mujhe mujko thoda kuchh bas mera meri bhi wala wali dijiye dena do laao lao de bhejo mujhey dikha chahie telugu hindi kavali kavalii rupey rs bhai anna something delicious simple that this which it such comes has gets can deliver delivered serves total shall be complete combo plan with plans meal only delicious buy get right now regular large special small medium size yes go ahead and add where there fresh menu have actually my please favour recommend don t yet show find order buy add get want need have give like would looking fetch recommend suggest list please me my can could i a an the some something anything any whatever else to of by for at under below within up budget price rs inr rupees in less than around minutes min mins delivery time fast quick cheapest cheap cheaper fastest faster highest rating rated best top value more different new another other alternatives alternative similar only local nearby near available open restaurants restaurant from items item option options food dish dishes meal meals breakfast lunch dinner light spicy hot mild jain vegetarian nonveg veg vegan non healthy chinese street north south indian seafood desserts dessert sweet sweets compare and or without avoid exclude no not with allergic allergy am free is do just make two three four one ek mujhe chahiye dikhao khana sirf karo mat nahi ka ki ke andar bhi showme us recommend decide surprise usual people person servings today now snacks snack cuisine office them rating tasty quick arriving should arrives they choose".split()
)


def normalize_food(t):
    # "kar do" is an imperative here. Keep "do" elsewhere as a quantity.
    t = re.sub(r"\b(order|add|recommend|suggest|select)\s+kar\s+(?:do|de|dijiye|dena)\b", r"\1 karo", t)
    for alias, word in ALIASES.items():
        t = re.sub(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", word, t)
    # Remove a delivery verb as a unit so its "do" never becomes quantity two.
    t = re.sub(r"\b(?:bhej|bhejh|bhijwa|भेज)\s+(?:do|de|dena|dijiye|dijie|दो)\b|\b(?:bhejo|bhejna|भेजो)\b", " ", t)
    t = " ".join(t.split())
    t = re.sub(r"^दो (?=\S)", "two ", t)
    t = re.sub(r"^(?:(?:bhai|mujhe|mujhey|please|yaar|mere liye|zara)\s+)+(?=(?:ek|do|teen|chaar|[1-9]\d*)\s+)", "", t)
    return re.sub(r"^(teen|chaar) (?=\S)", lambda m: "three " if m[1] == "teen" else "four ", t)


def entity(t):
    clean = re.sub(
        r"\b(?:no|avoid|without|exclude|allergic to) (?:tree nuts?|peanuts?|nuts?|milk|dairy|eggs?|soy|gluten|shellfish)\b|\b(?:egg|gluten|nut|peanut|dairy|soy)[- ]free\b",
        " ",
        t,
    )
    return next(
        (word for word in TERMS if re.search(r"\b" + re.escape(word) + r"\b", clean)),
        "",
    )


def conflict(t, p):
    if not p:
        return ""
    clean = re.sub(
        r"\b(?:no|without|avoid|exclude|allergic to) (?:tree nuts?|\w+)|\b\w+[- ]free\b",
        " ",
        t,
    )
    for a in p["allergens"]:
        words = {
            "peanut": "peanuts?|groundnuts?|moongfali",
            "tree_nut": "tree nuts?|almonds?|cashews?",
            "dairy": "milk|dairy|paneer|butter",
            "egg": "eggs?",
            "shellfish": "prawns?|crab|shellfish",
        }.get(a, a)
        if re.search(r"\b(?:" + words + r")\b", clean):
            article = "an" if a[0].lower() in "aeiou" else "a"
            return f"Your profile lists {article} {a.replace('_', ' ')} allergy. I can’t recommend that. Look for alternatives without that listed allergen? Kitchen cross-contact is unknown."
    meat = re.search(
        r"\b(chicken|mutton|fish|prawns?|crab|meat|beef|pork|seafood)\b", clean
    )
    if (meat and p["diet"] != "nonveg") or (
        p["diet"] in ("veg", "jain") and re.search(r"\beggs?\b", clean)
    ):
        diet = {"veg": "vegetarian", "jain": "Jain", "eggetarian": "eggetarian"}[
            p["diet"]
        ]
        return f"Your {diet} profile excludes {meat[0] if meat else 'egg'}. Would you like a compatible alternative?"
    return ""


def unknown(t, query, cuisine, rest):
    match = UNLISTED.search(t)
    if match:
        return match[0]
    if query:
        t = t.replace(query, " ")
    if cuisine and not query:
        t = re.sub(r"\b" + re.escape(cuisine.lower().rstrip("s")) + r"s?\b", " ", t)
    if rest and not t.strip():
        return ""
    words = [
        w
        for w in re.findall("[a-z]+", t)
        if w not in GENERIC
        and w
        not in {
            "peanuts",
            "peanut",
            "soy",
            "milk",
            "dairy",
            "allergens",
            "nut",
            "nuts",
            "gluten",
            "shellfish",
            "tree",
            "egg",
            "eggs",
            "eggetarian",
            "teekha",
            "tikha",
            "kharcha",
            "sasta",
            "spice",
            "less",
            "cheap",
            "desi",
            "rupee",
            "healthy",
            "hunger",
            "hungry",
            "tired",
            "khana",
            "kavali",
            "rupaye",
            "tak",
            "bina",
            "veg",
            "shakahari",
            "nahi",
            "limit",
            "arrive",
            "would",
            "take",
            "your",
            "sure",
            "you",
            "cold",
            "great",
            "favourite",
            "favorite",
            "popular",
            "special",
            "good",
            "nice",
            "options",
            "din",
            "karna",
            "bas",
            "sirf",
        }
    ]
    if words:
        return " ".join(words[:4] + ([query] if query else []))
    return ""


def unavailable(p, query, cuisine, rest, filters, maximum, units=1):
    name = query or cuisine or "food"
    if not p:
        return f"No matching {name} within your budget and restrictions. Try a different dish?"
    matches = [
        d
        for d in D.values()
        if (not rest or d["restaurant_id"] == rest)
        and query in d["name"].lower()
        and cuisine.lower() in R[d["restaurant_id"]]["cuisine"].lower()
    ]
    local = [d for d in matches if R[d["restaurant_id"]]["city"] == p["city"]]
    opened = [d for d in local if R[d["restaurant_id"]]["is_open"]]
    diets = [
        d
        for d in opened
        if safe(d, p["diet"], [])
        and safe(d, filters.get("diet", "nonveg"), [])
        and (not filters.get("veg") or d["veg_type"] == "veg")
    ]
    eligible = [
        d
        for d in diets
        if safe(d, "nonveg", p["allergens"] + filters.get("exclude_allergens", []))
    ]
    if not matches:
        reason = f"No matching {name} on the menu"
    elif not local:
        reason = f"No matching {name} in {p['city']}"
    elif not opened:
        reason = f"All matching restaurants for {name} are closed"
    elif not diets:
        reason = f"No {name} meets your dietary restrictions"
    elif not eligible:
        reason = f"Listed allergens rule out the matching {name}. Kitchen cross-contact is unknown"
    elif min(x["price"] for x in eligible) > maximum:
        lowest = min(x["price"] for x in eligible)
        if units > 1:
            reason = f"{units} × {name} would cost at least ₹{lowest * units}"
        else:
            reason = f"No matching item fits your budget of ₹{maximum} per item for {name}"
    elif filters.get("max_eta"):
        reason = f"No eligible {name} fits the {filters['max_eta']}-minute delivery limit and other restrictions"
    else:
        reason = f"No {name} meets the current filters"
    return reason + ". Would you like to explore a different dish?"


def view(s, items, voice):
    s["options"] = items
    s["phase"] = "AWAITING_SELECTION"
    for key in ("clarification", "candidate", "cart_action", "focus"):
        s.pop(key, None)
    if items and voice:
        s["focus"] = min(items, key=lambda x: x["eta_minutes"])


async def navigate(t, s, emit, voice):
    more = t in (
        "show more",
        "more",
        "more options",
        "next page",
        "show more like this",
        "show similar options",
        "show me something different",
        "show something different",
        "show me more",
        "aur dikhao",
        "और दिखाओ",
        "और show",
        "ఇంకా show",
        "ఇంకా చూపించు",
    )
    back = t in (
        "go back to earlier options",
        "previous page",
        "earlier options",
        "back to options",
        "go back",
    )
    if not (more or back):
        return
    pages = s.get("results", [])
    if not pages:
        if t == "show similar options":
            return
        return "Which dish would you like to explore?"
    pos = s.get("page", 0)
    if back and s.get("clarification"):
        pass
    elif back:
        pos = max(0, pos - 3)
    elif pos + 3 >= len(pages):
        if emit:
            await emit({"shortlist": s.get("options", [])})
        return "No more matches under your current limits. Choose from this list or change a filter."
    else:
        pos += 3
    s["page"] = pos
    view(s, pages[pos : pos + 3], voice)
    if emit:
        await emit({"options": s["options"]})
    return "Here are the earlier options." if back else "Here are more matching dishes."


# A restaurant choice opens a menu. Only a subsequent dish choice may edit a cart.
_NEAR = re.compile(
    r"(?:(?:please|can you|could you|show me|show|list|find me|find|suggest|give me|"
    r"recommend|what are|which are|are there|any|some|the|a|all|top|best|three|3) )*"
    r"(?:(?:nearby|nearest|closest|near by|local|open|available|veg|vegetarian|"
    r"south indian|north indian|chinese|biryani|street food|desserts|healthy|seafood) )*"
    r"(?:restaurants?|restaurents?|restraunts?|places to eat|food places|eateries)"
    r"(?: (?:near me|around me|nearby|near by|in my area|near my location|"
    r"close to me|open now|open|please|dikhao|batao|chupinchu|"
    r"(?:under|below|within|up to) ₹?\d+(?: rupees)?))*"
)


async def nearby(t, s, call, emit, voice):
    from commerce import centers, distance
    from selection import ORDINALS

    t = " ".join(t.replace(",", " ").split())
    t = re.sub(r"^(?:mere aas paas(?: ke)?|mere paas ke|naa daggara) ", "nearby ", t)
    if t in ("आस पास के रेस्टोरेंट दिखाओ", "पास के रेस्टोरेंट दिखाओ",
             "దగ్గర్లో రెస్టారెంట్లు చూపించు", "nearby restaurants दिखाओ"):
        t = "nearby restaurants"
    page = s.pop("nearby_page", None)
    if page and s.get("phase") != "CHOOSING_RESTAURANT":
        page = None
    if _NEAR.fullmatch(t):
        for key in ("ticket", "_challenge", "options", "candidate", "focus",
                    "cart_action", "clarification", "meal_choices", "results",
                    "search", "requested", "option_units", "list_revision"):
            s.pop(key, None)
        s["phase"] = "IDLE"
        cart = await call("view_cart")
        city = cart["city"]
        profile = s.get("_profile", {})
        coords = profile.get("lat") is not None
        origin = (profile["lat"], profile["lng"]) if coords else centers[city]
        basis = "your saved location" if coords else f"{city} city centre"
        filters = s.setdefault("filters", {})
        if re.search(r"\bveg(?:etarian)?\b", t):
            filters["veg"] = True
        limit = re.search(r"(under|below|within|up to) ₹?(\d+)", t)
        if limit:
            s["cap"] = int(limit[2]) - int(limit[1] in ("under", "below"))
        cuisine = next((r["cuisine"] for r in R.values() if r["cuisine"].lower() in t), "")
        result = await call("search_restaurants", cuisine=cuisine, limit=1,
                            max_price=min(cart["budget"], s.get("cap", cart["budget"])),
                            **filters)
        # MCP returns all qualifying restaurants independently of the dish page.
        shops = []
        for r in result["restaurants"]:
            if r["city"] != city or not r["is_open"]:
                continue
            loc = R[r["id"]]
            km = distance(*origin, loc["lat"], loc["lng"])
            shops.append(dict(id=r["id"], name=r["name"], cuisine=r["cuisine"],
                              rating=r["rating"], km=round(km, 3)))
        shops.sort(key=lambda r: (r["km"], -r["rating"], r["id"]))
        if not shops:
            return f"No open restaurants in {city} match your current filters and budget."
        page = dict(rows=shops, start=0, basis=basis)
    elif page:
        shops = page["rows"]
        start = page["start"]
        visible = shops[start:start+3]
        if t in ("show more", "more", "more options", "show more restaurants",
                 "next page", "show me more", "aur dikhao"):
            if start + 3 < len(shops):
                page["start"] += 3
            else:
                s["nearby_page"] = page
                if emit:
                    await emit({"restaurants": visible})
                return "These are the last nearby matches. Which menu would you like?"
        elif t in ("go back", "previous page", "back", "previous"):
            page["start"] = max(0, start - 3)
        else:
            ref = re.sub(r"^(?:show me |show |open |choose |select |take me to |the |menu (?:for|of) |restaurant |option |number )+", "", t)
            ref = re.sub(r"(?: please| restaurant| one| option| menu|'s menu| wala)+$", "", ref)
            idx = ORDINALS.get(ref)
            if ref in ("nearest", "closest"):
                idx = 0
            if ref == "last":
                idx = len(visible)-1
            if idx is None:
                idx = next((i for i, r in enumerate(visible)
                            if r["name"].casefold() == ref), None)
            if idx is None and t not in ("menu", "show menu", "show me the menu"):
                s["phase"] = "IDLE"
                return None
            if idx is None or idx >= len(visible):
                s["nearby_page"] = page
                if emit:
                    await emit({"restaurants": visible})
                return "Which restaurant should I open? Choose a number from this list."
            shop = visible[idx]
            s["phase"] = "IDLE"
            cart = await call("view_cart")
            menu = await call("search_restaurants", restaurant_id=shop["id"], limit=100,
                              max_price=min(cart["budget"], s.get("cap", cart["budget"])),
                              **s.get("filters", {}))
            dishes = menu["dishes"]
            if not dishes:
                return "This menu is no longer available under your current limits."
            distinct = {}
            for d in dishes:
                distinct.setdefault(d["name"].split(" (")[0], d)
            ordered = list(distinct.values()) + [d for d in dishes if d not in distinct.values()]
            s.update(results=ordered, page=0, option_units=1, list_revision=cart["revision"],
                     search=("", ""), requested="")
            view(s, ordered[:3], voice)
            if emit:
                await emit({"options": s["options"]})
            return f"Here’s the menu at {shop['name']}. Which dish would you like?"
    else:
        return None
    s.update(nearby_page=page, phase="CHOOSING_RESTAURANT")
    rows = page["rows"][page["start"]:page["start"]+3]
    if emit:
        await emit({"restaurants": rows, "more_restaurants": page["start"] + 3 < len(page["rows"]),
                    "previous_restaurants": page["start"] > 0})
    return f"Open restaurants by distance from {page['basis']}. Which menu would you like?"
