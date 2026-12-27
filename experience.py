"""Profile-aware discovery, selection and bounded meal planning."""

from storefront import NAMES, display
from collections import Counter, defaultdict
import json, time
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from commerce import (
    D,
    R,
    MENUS,
    db,
    uid,
    account,
    dish,
    safe,
    normalize,
    dietType,
    add_to_cart,
    digest,
)

router = APIRouter()
states = {}
locks = {}


class Taste(BaseModel):
    favorites: list[str] = Field(default_factory=list, max_length=100)
    cuisines: list[str] = Field(default_factory=list, max_length=10)
    spice: int = Field(0, ge=0, le=5)
    since: float = 0


def preferences(c):
    row = c.execute(
        "SELECT settings FROM tastes WHERE owner=?", (uid.get(),)
    ).fetchone()
    prefs = Taste.model_validate_json(row[0]) if row else Taste()
    purchases = [
        json.loads(x[0])["cart"]
        for x in c.execute(
            "SELECT receipt FROM orders WHERE user=? AND cancelled=0 AND created>? ORDER BY created DESC LIMIT 40",
            (uid.get(), prefs.since),
        )
    ]
    frequent = Counter(o["items"][0]["restaurant_id"] for o in purchases)
    totals = [o["total"] for o in purchases]
    return dict(
        **prefs.model_dump(),
        frequent=[k for k, v in frequent.most_common(3)],
        range=[min(totals), max(totals)] if totals else [],
        recent=purchases[:4],
    )


@router.put("/api/taste")
def change(t: Taste, reset: bool = False):
    if any(k not in D for k in t.favorites) or any(
        k not in {r["cuisine"] for r in R.values()} for k in t.cuisines
    ):
        raise HTTPException(422, "Unknown dish or cuisine")
    with db() as c:
        t.since = time.time() if reset else preferences(c)["since"]
        c.execute(
            "INSERT INTO tastes VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET settings=excluded.settings",
            (uid.get(), t.model_dump_json()),
        )
        return preferences(c)


def allowed(p, session, restaurant="", include_closed=False):
    filters = session.get("filters", {})
    cap = min(p.budget, session.get("cap", p.budget))
    for rid, r in R.items():
        if (
            restaurant
            and rid != restaurant
            or r["city"] != p.city
            or not (r["is_open"] or include_closed)
        ):
            continue
        for d in MENUS[rid]:
            if (
                not safe(d, p.diet, p.allergens)
                or not safe(
                    d,
                    filters.get("diet", "nonveg"),
                    filters.get("exclude_allergens", []),
                )
                or filters.get("veg")
                and d["veg_type"] != "veg"
                or not filters.get("min_spice", 0)
                <= d["spice_level"]
                <= filters.get("max_spice", 5)
                or d["price"] > cap
            ):
                continue
            x = display(dish(d, p))
            if x["eta_minutes"] <= filters.get("max_eta", 99999):
                yield x


def session(request):
    key = digest(request.state.token)
    if key not in states:
        with db() as c:
            row = c.execute(
                "SELECT context FROM conversations WHERE session_hash=?", (key,)
            ).fetchone()
        states.setdefault(key, json.loads(row[0]) if row else {})
    return states[key]


@router.get("/api/discovery")
def discover(request: Request, q: str = "", restaurant: str = "", offset: int = 0):
    with db() as c:
        _, p, _ = account(c)
        taste = preferences(c)
    grouped = defaultdict(list)
    term = q.casefold().strip()
    for x in allowed(p, session(request), restaurant, True):
        r = R[x["restaurant_id"]]
        # Only an exact legacy name may resolve a mismatched catalogue label.
        if term == r["name"].casefold() or any(
            term in label.casefold()
            for label in (x["restaurant"], r["cuisine"], x["name"])
        ):
            grouped[r["id"]].append(x)

    def covers(rid, items):
        # Prefer the specialty on the sign, but only among eligible menu items.
        for word in ("Dosa", "Biryani", "Salad", "Bowl"):
            if word in NAMES[rid]:
                return [d for d in items if word in d["name"]] or items
        return items

    restaurants = []
    categories = {}
    eligible = []
    for k, items in grouped.items():
        r = R[k]
        prices = [d["price"] for d in items]
        items.sort(key=lambda d: (-d["rating"], d["price"]))
        restaurants.append(
            dict(
                id=k,
                name=NAMES[k],
                catalogue_name=r["name"],
                rating=r["rating"],
                cuisine=r["cuisine"],
                open=r["is_open"],
                photo=covers(k, items)[0]["name"],
                km=items[0]["distance_km"],
                eta=min(d["eta_minutes"] for d in items),
                low=min(prices),
                high=max(prices),
                count=len(items),
            )
        )
        if r["is_open"]:
            eligible.extend(items)
            categories.setdefault(r["cuisine"], items[0]["name"])
            for d in items:
                for word in ["Dosa", "Paneer", "Biryani", "Paratha", "Rice", "Idli"]:
                    if word in d["name"]:
                        categories.setdefault(word, d["name"])
        elif restaurant:
            eligible.extend(items)
    restaurants.sort(key=lambda r: (not r["open"], -r["rating"], r["km"]))
    eligible.sort(key=lambda d: (-d["rating"], d["price"]))
    if q or restaurant:
        start = max(offset, 0)
        return dict(
            restaurants=restaurants,
            dishes=eligible[start : start + 30],
            count=len(eligible),
        )

    def distinct(seq, n=5):
        unique = {}
        for x in seq:
            unique.setdefault(x["name"].split(" (")[0], x)
            if len(unique) == n:
                break
        return list(unique.values())

    used = set()
    for label in sorted(
        list(categories), key=lambda z: z in {r["cuisine"] for r in restaurants}
    ):
        pool = [
            d
            for d in eligible
            if label in (d["name"], R[d["restaurant_id"]]["cuisine"])
            or label in d["name"]
        ]
        match = next((d for d in pool if base_name(d) not in used), None)
        if match:
            categories[label] = match["name"]
            used.add(base_name(match))
        else:
            categories.pop(label)
    for r in restaurants:
        items = covers(r["id"], grouped[r["id"]])
        d = next((x for x in items if base_name(x) not in used), items[0])
        r["photo"] = d["name"]
        used.add(base_name(d))
    cheap = {
        str(i): distinct([d for d in eligible if d["price"] < i])
        for i in (100, 200, 300)
    }
    return dict(
        restaurants=restaurants,
        categories=categories,
        cheap=cheap,
        fast=distinct(sorted(eligible, key=lambda d: d["eta_minutes"])),
        taste=taste,
        saved=[d for d in eligible if d["id"] in taste["favorites"]],
        cuisines=sorted({r["cuisine"] for r in R.values()}),
    )


class Meal(BaseModel):
    requested: str = Field("", max_length=80)
    breakfast: bool = False
    complete: bool = False
    people: int = Field(2, ge=1, le=12)
    budget: int = Field(500, ge=1, le=100000)
    minutes: int = Field(180, ge=1, le=600)
    cuisine: str = ""
    min_spice: int = Field(0, ge=0, le=5)
    diet: dietType = "nonveg"
    avoid: list[str] = []
    restaurant: str = ""


def base_name(x):
    return x["name"].split(" (")[0]


def course(x):
    name = base_name(x).lower()
    for kind, words in (
        ("dessert", ("jamun", "rasmalai", "custard", "brownie", "chikki")),
        ("beverage", ("coffee", "juice", "lassi", "chai", "milkshake")),
        ("breakfast", ("idli", "dosa", "medu vada", "upma", "paratha")),
        ("snack", ("vada pav", "chaat", "puri", "dabeli")),
        ("starter", ("fish fry", "chilli paneer", "manchurian")),
        ("side", ("jeera rice",)),
    ):
        if any(word in name for word in words):
            return kind
    return "main"


def optimize(p, s, m, taste, guests=()):
    hour = time.gmtime(time.time() + 19800).tm_hour
    breakfast = 5 <= hour < 11
    sweet = m.cuisine.casefold() == "desserts"

    cap = min(p.budget, s.get("cap", p.budget), m.budget)
    avoid = normalize(m.avoid)
    sides = defaultdict(list)
    groups = defaultdict(list)
    for x in allowed(p, s, m.restaurant):
        rid = x["restaurant_id"]
        if (
            x["price"] <= cap
            and x["eta_minutes"] <= m.minutes
            and x["spice_level"] >= m.min_spice
            and (not m.cuisine or R[rid]["cuisine"] == m.cuisine)
            and safe(x, m.diet, avoid)
            and all(safe(x, g.diet, g.allergens) for g in guests)
        ):
            role = course(x)
            if m.complete and (
                role in ("beverage", "starter", "side")
                or base_name(x) in ("Medu Vada", "Aloo Paratha")
            ):
                sides[rid].append(dict(x, course=role))
            if m.requested and m.requested not in x["name"].lower():
                continue
            if m.breakfast and role != "breakfast":
                continue
            if sweet and role != "dessert":
                continue
            if not sweet and role not in ("main", "breakfast"):
                continue
            groups[rid].append(dict(x, course=role))
    solutions = []
    # Bounded beam per restaurant. Retain extremes for each objective and variety.
    for rid, items in groups.items():
        lookup = {x["id"]: x for x in items}
        bases = {i: base_name(d) for i, d in lookup.items()}
        beam = {(): (0, 0, 0, 0)}
        for _ in range(m.people):
            candidates = {}
            for ids, (price, eta, rating, bonus) in beam.items():
                for d in items:
                    cost = price + d["price"]
                    if cost > cap:
                        continue
                    key = tuple(sorted((*ids, d["id"])))
                    if key not in candidates:
                        pref = (
                            (d["id"] in taste["favorites"])
                            + (R[rid]["cuisine"] in taste["cuisines"])
                            + (taste["spice"] == d["spice_level"])
                            + (d["course"] == ("breakfast" if breakfast else "main"))
                        )
                        candidates[key] = (
                            cost,
                            max(eta, d["eta_minutes"]),
                            rating + d["rating"],
                            bonus + pref,
                        )

            def rank(k, idx):
                total, eta, rating, bonus = candidates[k]
                return (
                    -len({bases[i] for i in k}),
                    (total * (1 - 0.025 * bonus) - rating * 5, eta, -rating)[idx],
                    -bonus,
                    total,
                    -rating,
                    k,
                )

            beam = {
                k: candidates[k]
                for idx in range(3)
                for k in sorted(candidates, key=lambda k: rank(k, idx))[:6]
            }
            if not beam:
                break
        for ids, (total, eta, rating, bonus) in beam.items():
            if m.complete:
                for roles in [("side", "starter"), ("beverage",)]:
                    extra = min(
                        (
                            d
                            for d in sides[rid]
                            if (
                                d["course"] in roles
                                or (
                                    "side" in roles
                                    and base_name(d) in ("Medu Vada", "Aloo Paratha")
                                )
                            )
                            and base_name(d) not in {bases[i] for i in ids}
                            and total + d["price"] <= cap
                        ),
                        key=lambda d: (d["price"], -d["rating"]),
                        default=None,
                    )
                    if extra:
                        i = extra["id"]
                        ids = ids + (i,)
                        lookup[i] = extra
                        bases[i] = base_name(extra)
                        total += extra["price"]
                        eta = max(eta, extra["eta_minutes"])
                        rating += extra["rating"]
            solutions.append(
                dict(
                    items=[
                        dict(lookup[i], quantity=n) for i, n in Counter(ids).items()
                    ],
                    total=total,
                    eta=eta,
                    remaining=cap - total,
                    rating=round(rating / len(ids), 2),
                    people=m.people,
                    preference=bonus,
                    variety=len({bases[i] for i in ids}),
                    signature=tuple(sorted(bases[i] for i in ids)),
                    restaurant=NAMES[rid],
                )
            )
    selected = []
    # Compare equally varied meals first. Do not repeat a dish combination
    # under a different size label, even when multiple shops offer it.
    used = set()
    for title, metric in [
        (
            "Best value",
            lambda x: (
                x["total"]
                / max(x["rating"], 0.1)
                / (1 + 0.03 * x["preference"] / m.people)
            ),
        ),
        ("Fastest", lambda x: x["eta"]),
        ("Highest rated", lambda x: -x["rating"]),
    ]:
        if not solutions:
            break
        variety = max(x["variety"] for x in solutions)
        available = [
            x
            for x in solutions
            if x["variety"] == variety and x["signature"] not in used
        ]
        if not available:
            break
        winner = min(
            available,
            key=lambda x: (
                metric(x),
                -x["preference"],
                x["total"],
                x["eta"],
                -x["rating"],
            ),
        )
        used.add(winner["signature"])
        winner["title"] = title
        reason = {
            "Best value": "Balances price, ratings and preferences",
            "Fastest": "Shortest ETA among remaining choices",
            "Highest rated": "Best average dish rating among remaining choices",
        }[title]
        winner["why"] = (
            f"{reason} · {variety} distinct {'dish' if variety == 1 else 'dishes'}."
        )
        selected.append(winner)
    return selected


@router.post("/api/plans")
def plans(request: Request, m: Meal):
    with db() as c:
        _, p, _ = account(c)
        taste = preferences(c)
    try:
        return optimize(p, session(request), m, taste)
    except ValueError as e:
        raise HTTPException(400, str(e))


class Selection(BaseModel):
    revision: int
    items: dict[str, int] = Field(max_length=25)
    replace: bool = False
    plan: Meal | None = None


@router.post("/api/select")
async def select(request: Request, a: Selection):
    import asyncio

    key = digest(request.state.token)
    async with locks.setdefault(key, asyncio.Lock()):
        s = session(request)
        with db() as c:
            _, p, cart = account(c)
            taste = preferences(c)
        if a.plan:
            if not any(
                {x["id"]: x["quantity"] for x in plan["items"]} == a.items
                for plan in optimize(p, s, a.plan, taste)
            ):
                raise HTTPException(409, "Plan changed. Recalculate before adding.")
        if not a.replace:
            for k, v in cart.items():
                a.items[k] = a.items.get(k, 0) + v
        eligible = {x["id"] for x in allowed(p, s)}
        if any(i not in eligible for i in a.items):
            raise HTTPException(
                409,
                "That selection conflicts with your profile, budget, availability or time limit.",
            )
        if sum(D[i]["price"] * n for i, n in a.items.items()) > s.get("cap", p.budget):
            raise HTTPException(
                409,
                "This exceeds your chat budget. Reduce the quantity or clear the cart.",
            )
        try:
            if not a.items:
                result = add_to_cart("", mode="clear", revision=a.revision)
            else:
                result = add_to_cart(
                    "", items=a.items, replace_cart=True, revision=a.revision
                )
        except ValueError as e:
            raise HTTPException(409, str(e))
        s.pop("ticket", None)
        if not a.items:
            turns = s.get("_turns", [])
            restrictions = {
                k: v
                for k, v in s.get("filters", {}).items()
                if k in ("diet", "veg", "exclude_allergens")
            }
            s.clear()
            s["filters"] = restrictions
            s["_turns"] = turns
        s.update(
            revision=result.revision,
            selected=[x.model_dump() for x in result.items],
            phase="IDLE",
        )
        for attr in (
            "options",
            "candidate",
            "focus",
            "_challenge",
            "undo",
            "cart_action",
            "meal_choices",
            "nearby_page",
            "clarification",
            "results",
            "requested",
        ):
            s.pop(attr, None)
        with db() as c:
            c.execute(
                "INSERT INTO conversations VALUES(?,?) ON CONFLICT(session_hash) DO UPDATE SET context=excluded.context",
                (key, json.dumps({k: v for k, v in s.items() if k not in ("taste", "_profile")})),
            )
        return display(result.model_dump())


@router.get("/api/messages")
def messages(request: Request):
    with db() as c:
        row = c.execute(
            "SELECT entries FROM transcript WHERE session_hash=?",
            (digest(request.state.token),),
        ).fetchone()
        return json.loads(row[0]) if row else []


def plans_for_chat(t, s, requested="", restaurant=""):
    import re

    with db() as c:
        _, p, _ = account(c)
    people = re.search(r"for (two|three|four|\d+)", t)
    eta = re.search(r"(\d+)\s*min", t)
    count = {"two": 2, "three": 3, "four": 4}.get(people[1], people[1]) if people else 2
    avoid = [
        x
        for x in (
            "peanut",
            "nuts",
            "milk",
            "shellfish",
            "gluten",
            "soy",
            "dairy",
            "egg",
        )
        if re.search(r"(?:no |without |avoid |allergic to )" + x, t)
    ]
    m = Meal(
        complete="complete meal" in t or "combo" in t or "breakfast" in t,
        requested=requested,
        restaurant=restaurant,
        breakfast="breakfast" in t,
        people=int(count) if people or "complete meal" not in t else 1,
        budget=p.budget,
        minutes=int(eta[1]) if eta else 180,
        avoid=avoid,
        diet="jain" if "jain" in t else "veg" if "veg" in t else "nonveg",
        min_spice=4 if "spicy" in t else 0,
        cuisine="Desserts"
        if "dessert" in t
        else next((r["cuisine"] for r in R.values() if r["cuisine"].lower() in t), ""),
    )
    return [dict(x, request=m.model_dump()) for x in optimize(p, s, m, s["taste"])]
