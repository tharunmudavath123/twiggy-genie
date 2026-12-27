import hashlib
import json
import math
import os
import secrets
from storage import db, pool
import time
from functools import lru_cache
from contextvars import ContextVar
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, field_validator, model_validator


def read(name):
    return json.loads((Path(__file__).parent / "data" / f"{name}.json").read_text())


R = {
    r["id"]: {k: v for k, v in r.items() if k != "description"}
    for r in read("restaurants")
}
D = {d["id"]: d for d in read("dishes")}
if (
    set(R) != {f"R{i:03}" for i in range(1, 121)}
    or set(D) != {f"D{i:04}" for i in range(1, 3001)}
    or any(sum(d["restaurant_id"] == i for d in D.values()) != 25 for i in R)
    or any(
        type(d["price"]) is not int
        or d["price"] <= 0
        or d["veg_type"] not in {"veg", "egg", "nonveg"}
        for d in D.values()
    )
):
    raise RuntimeError("Invalid challenge catalogue")
SPEED = float(os.getenv("TRAVEL_KMH", "20"))
STEP = float(os.getenv("STEP_SECONDS", "12"))
TTL = int(os.getenv("PREVIEW_SECONDS", "300"))
if min(SPEED, STEP, TTL) <= 0:
    raise RuntimeError("Positive timing parameters required")
cities = {r["city"] for r in R.values()}
centers = {
    c: tuple(
        sum(r[k] for r in R.values() if r["city"] == c)
        / sum(r["city"] == c for r in R.values())
        for k in ("lat", "lng")
    )
    for c in cities
}
dietType = Literal["veg", "jain", "eggetarian", "nonveg"]


def normalize(values):
    names = {
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "moongfali": "peanut",
        "soybean": "soy",
        "soybeans": "soy",
        "cashew": "tree_nut",
        "cashews": "tree_nut",
        "almond": "tree_nut",
        "almonds": "tree_nut",
        "shrimp": "shellfish",
        "prawns": "shellfish",
        "prawn": "shellfish",
        "wheat": "gluten",
        "peanuts": "peanut",
        "tree_nuts": "tree_nut",
        "milk": "dairy",
        "eggs": "egg",
        "soya": "soy",
        "nuts": "nuts",
    }
    out = set()
    for name in values:
        key = "_".join(name.lower().split()).replace("-", "_")
        key = names.get(key, key)
        if key in ("nut", "nuts"):
            out.update(["tree_nut", "peanut"])
        elif key in (
            "tree_nut",
            "peanut",
            "egg",
            "gluten",
            "soy",
            "shellfish",
            "dairy",
        ):
            out.add(key)
        else:
            raise ValueError("Unsupported allergen. Check the seven catalogue labels.")
    return sorted(out)


class Profile(BaseModel):
    city: str
    diet: dietType
    allergens: list[str] = []
    budget: int = Field(500, gt=0, le=100000)
    address: str = Field("City centre", min_length=1, max_length=240)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def canonical(cls, v):
        x = v.strip().title()
        return {"Bangalore": "Bengaluru", "Bombay": "Mumbai", "New Delhi": "Delhi"}.get(
            x, x
        )

    @field_validator("allergens")
    @classmethod
    def clean(cls, v):
        return normalize(v)

    @model_validator(mode="after")
    def location(self):
        if self.city not in cities or (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Choose a service city and supply both coordinates or neither."
            )
        return self


uid = ContextVar("uid")


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def nonce():
    return secrets.token_urlsafe(32)


with db() as c:
    c.executescript("""
 CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,profile TEXT,cart TEXT DEFAULT '{}',ticket TEXT,expires REAL,stage INTEGER DEFAULT 0,revision INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,user INTEGER,expires REAL);
 CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user INTEGER,receipt TEXT,created REAL,cancelled INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS invites(owner INTEGER PRIMARY KEY, hash TEXT UNIQUE, restaurant TEXT, expires REAL);
 CREATE TABLE IF NOT EXISTS contributions(invite TEXT, guest INTEGER REFERENCES users(id),dish TEXT,PRIMARY KEY(invite,guest,dish));
 CREATE TABLE IF NOT EXISTS events(order_id TEXT REFERENCES orders(id),status TEXT,at REAL,PRIMARY KEY(order_id,status));
 CREATE TABLE IF NOT EXISTS tastes(owner INTEGER PRIMARY KEY REFERENCES users(id),settings TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS conversations(session_hash TEXT PRIMARY KEY,context TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS transcript(session_hash TEXT PRIMARY KEY,entries TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
 CREATE INDEX IF NOT EXISTS invite_expiry ON invites(expires);
 CREATE INDEX IF NOT EXISTS active_orders ON orders(cancelled,created);
 CREATE INDEX IF NOT EXISTS recent ON orders(user,created);
 CREATE INDEX IF NOT EXISTS user_sessions ON sessions(user);
 CREATE INDEX IF NOT EXISTS guest_contributions ON contributions(guest);
 """)

    if pool:
        c.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS binding TEXT")
    elif "binding" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:
        c.execute("ALTER TABLE users ADD COLUMN binding TEXT")


def account(c):
    row = c.execute("SELECT * FROM users WHERE id=?", (uid.get(),)).fetchone()
    return row, Profile.model_validate_json(row["profile"]), json.loads(row["cart"])


def safe(d, diet, avoid):
    return (
        diet == "nonveg"
        or (diet == "eggetarian" and d["veg_type"] != "nonveg")
        or (d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"]))
    ) and not set(avoid).intersection(d["allergens"])


MENUS = {key: [] for key in R}
for item in D.values():
    MENUS[item["restaurant_id"]].append(item)


@lru_cache(maxsize=4096)
def distance(a, b, lat2, lon2):
    lat, lon, x, y = map(math.radians, (a, b, lat2, lon2))
    h = (
        math.sin((x - lat) / 2) ** 2
        + math.cos(lat) * math.cos(x) * math.sin((y - lon) / 2) ** 2
    )
    km = 12742 * math.asin(math.sqrt(min(1, h)))
    return km


def dish(d, p):
    r = R[d["restaurant_id"]]
    a, b = centers[p.city] if p.lat is None else (p.lat, p.lng)
    km = distance(a, b, r["lat"], r["lng"])
    travel = math.ceil(km * 60 / SPEED)
    return dict(
        d,
        restaurant=r["name"],
        distance_km=round(km, 3),
        travel_minutes=travel,
        eta_minutes=d["prep_minutes"] + travel,
    )


class Dish(BaseModel):
    id: str
    restaurant_id: str
    restaurant: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    distance_km: float = 0
    travel_minutes: int = 0
    prep_minutes: int
    eta_minutes: int
    rating: float


class Restaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    city: str
    is_open: bool


class Results(BaseModel):
    restaurants: list[Restaurant]
    dishes: list[Dish]


class Line(Dish):
    quantity: int


class Cart(BaseModel):
    checks: dict[str, bool] = {}
    location_basis: str = "city centroid"
    address: str = ""
    city: str = ""
    fees: int = 0

    budget: int = 500
    items: list[Line]
    total: int
    eta_minutes: int
    revision: int
    confirmation_id: str | None = None
    expires_at: float | None = None
    requires_second_confirmation: bool = False


class Event(BaseModel):
    status: str
    at: float


class Order(BaseModel):
    events: list[Event] = []
    order_id: str
    status: str
    cart: Cart
    address: str
    city: str


hosts = os.getenv("MCP_HOSTS", "localhost:*,127.0.0.1:*,testserver").split(",")
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    hosts.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
mcp = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=hosts,
        allowed_origins=["https://" + h for h in hosts]
        + ["http://localhost:*", "http://127.0.0.1:*"],
    ),
)


@mcp.tool()
def search_restaurants(
    query: str = "",
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    min_spice: int = 1,
    max_spice: int = 5,
    diet: dietType = "nonveg",
    exclude_allergens: list[str] | None = None,
    restaurant_id: str = "",
    limit: int = 30,
    offset: int = 0,
    min_price: int = 0,
    city: str = "",
    jain_friendly: bool = False,
) -> Results:
    """Open local matches. Filters only tighten profile. max_eta in minutes, min_rating for restaurant, max_price per dish. Query matches a dish or restaurant."""
    with db() as c:
        _, p, _ = account(c)
    if city and Profile.canonical(city) != p.city:
        return Results(restaurants=[], dishes=[])
    if jain_friendly:
        diet = "jain"
    avoid = normalize(exclude_allergens or [])
    rs = {
        i: r
        for i, r in R.items()
        if r["city"] == p.city
        and r["is_open"]
        and r["rating"] >= min_rating
        and cuisine.lower() in r["cuisine"].lower()
        and (not restaurant_id or i == restaurant_id)
    }
    hits = []
    needle = query.casefold().strip()
    for d in (d for rid in rs for d in MENUS[rid]):
        i = d["restaurant_id"]
        if (
            i not in rs
            or needle
            and needle not in (d["name"] + " " + rs[i]["name"]).casefold()
        ):
            continue
        if veg and d["veg_type"] != "veg":
            continue
        if not safe(d, p.diet, p.allergens) or not safe(d, diet, avoid):
            continue
        if (
            d["price"] < min_price
            or d["price"]
            > min(p.budget, max_price if max_price is not None else p.budget)
            or not min_spice <= d["spice_level"] <= max_spice
        ):
            continue
        x = dish(d, p)
        if max_eta is None or x["eta_minutes"] <= max_eta:
            hits.append(x)
    import heapq

    def ranking(x):
        return (-x["rating"], x["eta_minutes"], x["price"])

    best = {}
    for x in hits:
        rid = x["restaurant_id"]
        if rid not in best or ranking(x) < ranking(best[rid]):
            best[rid] = x
    hits = heapq.nsmallest(max(0, offset) + max(1, min(limit, 100)), hits, key=ranking)
    return Results(
        restaurants=[
            rs[x["restaurant_id"]] for x in sorted(best.values(), key=ranking)
        ],
        dishes=hits[max(0, offset) : max(0, offset) + max(1, min(limit, 100))],
    )


@mcp.tool()
def get_menu(restaurant_id: str) -> Results:
    """Local restaurant and diet/allergen compatible items. Check is_open and budget before adding."""
    with db() as c:
        _, p, _ = account(c)
    r = R.get(restaurant_id)
    if not r or r["city"] != p.city:
        raise ValueError("Restaurant unavailable in this city.")
    return Results(
        restaurants=[r],
        dishes=[
            dish(d, p)
            for d in MENUS[restaurant_id]
            if d["restaurant_id"] == restaurant_id and safe(d, p.diet, p.allergens)
        ],
    )


def quote(cart, p, rev):
    items = []
    for i, n in cart.items():
        d = D.get(i)
        if not d or not 1 <= n <= 99:
            raise ValueError(
                "UNKNOWN_DISH: Unknown dish."
                if not d
                else "INVALID_QUANTITY: Use 1–99."
            )
        r = R[d["restaurant_id"]]
        if r["city"] != p.city or not r["is_open"]:
            raise ValueError(
                "RESTAURANT_CLOSED: Restaurant closed or outside your city."
            )
        if not safe(d, p.diet, p.allergens):
            if set(d["allergens"]) & set(p.allergens):
                raise ValueError("ALLERGEN_CONFLICT: Listed allergen conflict.")
            raise ValueError("DIET_VIOLATION: Diet conflict.")
        items.append(dict(dish(d, p), quantity=n))
    if len({x["restaurant_id"] for x in items}) > 1:
        raise ValueError("One restaurant per cart. Clear the cart first.")
    total = sum(x["price"] * x["quantity"] for x in items)
    if total > p.budget:
        raise ValueError(
            f"BUDGET_EXCEEDED: ₹{total} exceeds your ₹{p.budget} budget. Reduce the quantity or change your profile."
        )
    return Cart(
        checks={"diet": True, "listed_allergens": True, "budget": True, "open": True}
        if items
        else {},
        location_basis="city centroid" if p.lat is None else "provided coordinates",
        address=p.address,
        city=p.city,
        budget=p.budget,
        items=items,
        total=total,
        revision=rev,
        eta_minutes=max((x["eta_minutes"] for x in items), default=0),
        requires_second_confirmation=total > 2000,
    )


@mcp.tool()
def view_cart() -> Cart:
    """Current cart and revision."""
    with db() as c:
        row, p, cart = account(c)
        return quote(cart, p, row["revision"])


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    items: dict[str, int] | None = None,
    replace_cart: bool = False,
    mode: Literal["add", "set", "replace", "clear"] = "add",
    replace_id: str = "",
    max_eta: int | None = None,
    revision: int | None = None,
) -> Cart:
    """Add units, set absolute quantity (0 removes), replace replace_id, or clear with mode="clear" and dish_id="". Empty dish_id alone does not clear the cart. Invalidates previews."""
    with db() as c:
        row, p, cart = account(c)
        if revision is not None and revision != row["revision"]:
            raise ValueError("CART_CHANGED: Cart changed. Review it again.")
        if items is not None:
            if (
                mode != "add"
                or not items
                or len(items) > 25
                or any(n < 1 or n > 99 for n in items.values())
            ):
                raise ValueError("INVALID_QUANTITY: Invalid basket.")
            if replace_cart:
                if revision is None:
                    raise ValueError("CART_CHANGED: Supply revision to replace.")
                cart = {}
            for key, count in items.items():
                cart[key] = cart.get(key, 0) + count
        elif mode == "clear":
            cart = {}
        elif mode == "set" and quantity == 0:
            cart.pop(dish_id, None)
        else:
            if quantity <= 0:
                raise ValueError("INVALID_QUANTITY: Positive quantity required.")
            if mode == "replace":
                if replace_id not in cart:
                    raise ValueError("Missing item.")
                del cart[replace_id]
            cart[dish_id] = quantity + (0 if mode == "set" else cart.get(dish_id, 0))
        result = quote(cart, p, row["revision"] + 1)
        if max_eta is not None and result.eta_minutes > max_eta:
            raise ValueError("ETA_EXCEEDED: Delivery estimate exceeds your time limit.")
        c.execute(
            "UPDATE users SET cart=?,revision=revision+1,ticket=NULL,stage=0 WHERE id=?",
            (json.dumps(cart), uid.get()),
        )
        if (
            not cart
            or mode == "replace"
            or (
                replace_cart
                and any(
                    k not in cart or cart[k] < v
                    for k, v in json.loads(row["cart"]).items()
                )
            )
        ):
            c.execute("DELETE FROM invites WHERE owner=?", (uid.get(),))
        return result


@mcp.tool()
def preview_order(
    previous_confirmation_id: str = "", revision: int | None = None
) -> Cart:
    """Show this preview and wait for yes. Above ₹2000 call again after yes with previous_confirmation_id, then obtain another yes before placement."""
    with db() as c:
        row, p, cart = account(c)
        if not cart:
            raise ValueError("Cart is empty.")
        if revision is not None and row["revision"] != revision:
            raise ValueError("CART_CHANGED: Cart changed.")
        result = quote(cart, p, row["revision"])
        binding = signature(p, result)
        if previous_confirmation_id:
            validate(row, previous_confirmation_id, binding)
            if row["stage"] != 1:
                raise ValueError("No second preview pending.")
            result.requires_second_confirmation = False
        result.confirmation_id = nonce()
        result.expires_at = time.time() + TTL
        c.execute(
            "UPDATE users SET binding=?,ticket=?,expires=?,stage=? WHERE id=?",
            (
                binding,
                digest(result.confirmation_id),
                result.expires_at,
                1 if result.requires_second_confirmation else 2,
                uid.get(),
            ),
        )
        return result


def signature(p, cart):
    return digest(p.model_dump_json() + cart.model_dump_json())


def validate(row, key, binding):
    if not key or len(key) != 43:
        raise ValueError("CONFIRMATION_REQUIRED: Preview first.")
    if row["ticket"] == digest(key) and row["expires"] <= time.time():
        raise ValueError("CONFIRMATION_EXPIRED: Preview expired.")
    if binding != row["binding"]:
        raise ValueError("CART_CHANGED: Preview again.")
    if not key or row["ticket"] != digest(key) or row["expires"] <= time.time():
        raise ValueError(
            "CONFIRMATION_REQUIRED: Invalid or expired confirmation. Preview again."
        )


@mcp.tool()
def place_order(confirmation_id: str = "") -> Order:
    """Only after explicit approval of the latest final preview. Single-use, expires at expires_at."""
    with db() as c:
        row, p, cart = account(c)
        current = quote(cart, p, row["revision"])
        validate(row, confirmation_id, signature(p, current))
        if row["stage"] != 2 or not cart:
            raise ValueError("CONFIRMATION_REQUIRED: Second confirmation required.")
        receipt = Order(
            order_id=nonce()[:16],
            status="PLACED",
            cart=current,
            address=p.address,
            city=p.city,
        )
        c.execute(
            "INSERT INTO orders VALUES(?,?,?,?,0)",
            (receipt.order_id, uid.get(), receipt.model_dump_json(), time.time()),
        )
        c.execute(
            "UPDATE users SET cart='{}',ticket=NULL,stage=0,revision=revision+1 WHERE id=?",
            (uid.get(),),
        )
        c.execute("DELETE FROM invites WHERE owner=?", (uid.get(),))
        receipt.events = advance(
            c,
            c.execute(
                "SELECT * FROM orders WHERE id=?", (receipt.order_id,)
            ).fetchone(),
        )
        return receipt


STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def advance(c, row):
    now = time.time()

    def record(status, at):
        c.execute(
            "INSERT INTO events VALUES(?,?,?) ON CONFLICT DO NOTHING",
            (row["id"], status, at),
        )

    if row["cancelled"]:
        record("CANCELLED", now)
    else:
        for i, status in enumerate(STAGES):
            at = row["created"] + i * STEP
            if i == 0 or now >= at:
                record(status, at)
    return [
        Event(**dict(e))
        for e in c.execute(
            "SELECT status,at FROM events WHERE order_id=? ORDER BY at, CASE status WHEN 'CANCELLED' THEN 1 ELSE 0 END",
            (row["id"],),
        )
    ]


def tick():
    with db() as c:
        for row in c.execute(
            "SELECT * FROM orders o WHERE cancelled=0 AND NOT EXISTS (SELECT 1 FROM events WHERE order_id=o.id AND status='DELIVERED')"
        ):
            advance(c, row)


def lifecycle(order_id, cancel=False):
    with db() as c:
        row = c.execute(
            "SELECT * FROM orders WHERE user=? AND (?='' OR id=?) ORDER BY created DESC LIMIT 1",
            (uid.get(), order_id, order_id),
        ).fetchone()
        if not row:
            raise ValueError("No matching order.")
        o = Order.model_validate_json(row["receipt"])
        o.events = advance(c, row)
        o.status = o.events[-1].status
        if cancel and not row["cancelled"]:
            if o.status not in STAGES[:2]:
                raise ValueError("Preparation has started.")
            c.execute("UPDATE orders SET cancelled=1 WHERE id=?", (o.order_id,))
            o.events = advance(c, dict(row) | {"cancelled": 1})
            o.status = "CANCELLED"
        return o


@mcp.tool()
def track_order(order_id: str = "") -> Order:
    """Track by ID, default latest."""
    return lifecycle(order_id)


@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel your order before preparation begins."""
    if not order_id:
        raise ValueError("Order ID required.")
    return lifecycle(order_id, True)
