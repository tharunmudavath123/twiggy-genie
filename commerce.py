import hashlib
import json
import math
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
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
        "peanuts": "peanut",
        "tree_nuts": "tree_nut",
        "milk": "dairy",
        "eggs": "egg",
        "soya": "soy",
        "nuts": "nuts",
    }
    out = set()
    for name in values:
        key = name.strip().lower().replace(" ", "_").replace("-", "_")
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


@contextmanager
def db():
    con = sqlite3.connect(os.getenv("DB", "twiggy.db"), timeout=8)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            yield con
    finally:
        con.close()


with db() as c:
    c.executescript("""
 CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,profile TEXT,cart TEXT DEFAULT '{}',ticket TEXT,expires REAL,stage INTEGER DEFAULT 0,revision INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,user INTEGER,expires REAL);
 CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user INTEGER,receipt TEXT,created REAL,cancelled INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS invites(owner INTEGER PRIMARY KEY, hash TEXT UNIQUE, restaurant TEXT, expires REAL);
 CREATE INDEX IF NOT EXISTS recent ON orders(user,created);
 """)


def account(c):
    row = c.execute("SELECT * FROM users WHERE id=?", (uid.get(),)).fetchone()
    return row, Profile.model_validate_json(row["profile"]), json.loads(row["cart"])


def safe(d, diet, avoid):
    return (
        diet == "nonveg"
        or (diet == "eggetarian" and d["veg_type"] != "nonveg")
        or (d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"]))
    ) and not set(avoid).intersection(d["allergens"])


def dish(d, p):
    r = R[d["restaurant_id"]]
    a, b = centers[p.city] if p.lat is None else (p.lat, p.lng)
    km = 111.2 * math.hypot(a - r["lat"], (b - r["lng"]) * math.cos(math.radians(a)))
    return dict(
        d, restaurant=r["name"], eta_minutes=d["prep_minutes"] + math.ceil(km * 3)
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
    budget: int = 500
    items: list[Line]
    total: int
    eta_minutes: int
    revision: int
    confirmation_id: str | None = None
    expires_at: float | None = None
    requires_second_confirmation: bool = False


class Order(BaseModel):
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
) -> Results:
    """Open local matches. Filters only tighten profile. max_eta in minutes, min_rating for restaurant, max_price per dish. Query matches a dish or restaurant."""
    with db() as c:
        _, p, _ = account(c)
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
    for d in D.values():
        i = d["restaurant_id"]
        if (
            i not in rs
            or query.lower() not in (d["name"] + " " + rs[i]["name"]).lower()
        ):
            continue
        if veg and d["veg_type"] != "veg":
            continue
        if not safe(d, p.diet, p.allergens) or not safe(d, diet, avoid):
            continue
        if (
            d["price"] > min(p.budget, max_price if max_price is not None else p.budget)
            or not min_spice <= d["spice_level"] <= max_spice
        ):
            continue
        x = dish(d, p)
        if max_eta is None or x["eta_minutes"] <= max_eta:
            hits.append(x)
    hits.sort(key=lambda x: (-x["rating"], x["eta_minutes"], x["price"]))
    return Results(
        restaurants=[rs[i] for i in dict.fromkeys(x["restaurant_id"] for x in hits)],
        dishes=hits[: max(1, min(limit, 100))],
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
            for d in D.values()
            if d["restaurant_id"] == restaurant_id and safe(d, p.diet, p.allergens)
        ],
    )


def quote(cart, p, rev):
    items = []
    for i, n in cart.items():
        d = D.get(i)
        if not d or not 1 <= n <= 99:
            raise ValueError("Unknown dish or quantity outside 1–99.")
        r = R[d["restaurant_id"]]
        if r["city"] != p.city or not r["is_open"]:
            raise ValueError("Restaurant closed or outside your city.")
        if not safe(d, p.diet, p.allergens):
            raise ValueError("Diet or allergen conflict.")
        items.append(dict(dish(d, p), quantity=n))
    if len({x["restaurant_id"] for x in items}) > 1:
        raise ValueError("One restaurant per cart. Clear the cart first.")
    total = sum(x["price"] * x["quantity"] for x in items)
    if total > p.budget:
        raise ValueError(
            f"₹{total} exceeds your ₹{p.budget} budget. Reduce the quantity or change your profile."
        )
    return Cart(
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
    mode: Literal["add", "set", "replace", "clear"] = "add",
    replace_id: str = "",
    revision: int | None = None,
) -> Cart:
    """Add units, set absolute quantity (0 removes), replace replace_id, or clear with empty dish_id. Invalidates previews."""
    with db() as c:
        row, p, cart = account(c)
        if revision is not None and revision != row["revision"]:
            raise ValueError("Cart changed. Review it again.")
        if mode == "clear":
            cart = {}
        elif mode == "set" and quantity == 0:
            cart.pop(dish_id, None)
        else:
            if quantity <= 0:
                raise ValueError("Positive quantity required.")
            if mode == "replace":
                if replace_id not in cart:
                    raise ValueError("Missing item.")
                del cart[replace_id]
            cart[dish_id] = quantity + (0 if mode == "set" else cart.get(dish_id, 0))
        result = quote(cart, p, row["revision"] + 1)
        c.execute(
            "UPDATE users SET cart=?,revision=revision+1,ticket=NULL,stage=0 WHERE id=?",
            (json.dumps(cart), uid.get()),
        )
        if not cart or mode == "replace":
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
            raise ValueError("Cart changed.")
        result = quote(cart, p, row["revision"])
        if previous_confirmation_id:
            validate(row, previous_confirmation_id)
            if row["stage"] != 1:
                raise ValueError("No second preview pending.")
            result.requires_second_confirmation = False
        result.confirmation_id = nonce()
        result.expires_at = time.time() + 180
        c.execute(
            "UPDATE users SET ticket=?,expires=?,stage=? WHERE id=?",
            (
                digest(result.confirmation_id),
                result.expires_at,
                1 if result.requires_second_confirmation else 2,
                uid.get(),
            ),
        )
        return result


def validate(row, key):
    if not key or row["ticket"] != digest(key) or row["expires"] <= time.time():
        raise ValueError("Invalid or expired confirmation. Preview again.")


@mcp.tool()
def place_order(confirmation_id: str) -> Order:
    """Only after explicit approval of the latest final preview. Single-use, expires in 180 seconds."""
    with db() as c:
        row, p, cart = account(c)
        validate(row, confirmation_id)
        if row["stage"] != 2 or not cart:
            raise ValueError("Second confirmation required.")
        receipt = Order(
            order_id=nonce()[:16],
            status="PLACED",
            cart=quote(cart, p, row["revision"]),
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
        return receipt


def lifecycle(order_id, cancel=False):
    with db() as c:
        row = c.execute(
            "SELECT * FROM orders WHERE user=? AND (?='' OR id=?) ORDER BY created DESC LIMIT 1",
            (uid.get(), order_id, order_id),
        ).fetchone()
        if not row:
            raise ValueError("No matching order.")
        o = Order.model_validate_json(row["receipt"])
        step = max(0, min(4, int((time.time() - row["created"]) / 12)))
        if cancel and step >= 2 and not row["cancelled"]:
            raise ValueError("Preparation has started.")
        if cancel:
            c.execute("UPDATE orders SET cancelled=1 WHERE id=?", (o.order_id,))
        o.status = (
            "CANCELLED"
            if cancel or row["cancelled"]
            else ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"][
                step
            ]
        )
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
