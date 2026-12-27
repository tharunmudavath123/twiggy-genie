"""Short-lived, add-only capability. Never expose another user's receipt or profile."""

import json
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from storefront import NAMES
from commerce import D, R, Profile, account, db, digest, nonce, quote, safe, uid

router = APIRouter()


@router.post("/api/share")
def share():
    with db() as c:
        _, _, cart = account(c)
        if not cart:
            raise HTTPException(400, "Add a dish to choose the group restaurant first.")
        code = nonce()
        restaurant = D[next(iter(cart))]["restaurant_id"]
        c.execute(
            "INSERT INTO invites VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET hash=excluded.hash,restaurant=excluded.restaurant,expires=excluded.expires",
            (uid.get(), digest(code), restaurant, time.time() + 900),
        )
        return {"code": code}


@router.delete("/api/share")
def revoke():
    with db() as c:
        c.execute("DELETE FROM invites WHERE owner=?", (uid.get(),))
    return {}


class Contribution(BaseModel):
    code: str = Field(min_length=40, max_length=50)
    dish_id: str = ""


@router.post("/api/group")
def contribute(data: Contribution):
    with db() as c:
        entry = c.execute(
            "SELECT * FROM invites WHERE hash=? AND expires>?",
            (digest(data.code), time.time()),
        ).fetchone()
        if not entry:
            raise HTTPException(410, "This invitation has ended.")
        owner = c.execute(
            "SELECT * FROM users WHERE id=?", (entry["owner"],)
        ).fetchone()
        host = Profile.model_validate_json(owner["profile"])
        guest = account(c)[1]
        cart = json.loads(owner["cart"])
        restaurant = entry["restaurant"]
        allowed = [
            d
            for d in D.values()
            if d["restaurant_id"] == restaurant
            and safe(d, guest.diet, guest.allergens)
            and safe(d, host.diet, host.allergens)
        ]
        if data.dish_id:
            if owner["id"] == uid.get():
                raise HTTPException(400, "Host adds through their own cart.")
            if not any(d["id"] == data.dish_id for d in allowed):
                raise HTTPException(400, "This dish is unavailable.")
            if not c.execute(
                "INSERT INTO contributions VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (entry["hash"], uid.get(), data.dish_id),
            ).rowcount:
                raise HTTPException(
                    409, "You already contributed this dish on this invitation."
                )
            cart[data.dish_id] = cart.get(data.dish_id, 0) + 1
            try:
                quote(cart, host, owner["revision"] + 1)
            except ValueError:
                raise HTTPException(400, "The group cart cannot accept this addition.")
            c.execute(
                "UPDATE users SET cart=?,revision=revision+1,ticket=NULL,stage=0 WHERE id=?",
                (json.dumps(cart), owner["id"]),
            )
        return {
            "restaurant": NAMES[restaurant],
            "restaurant_id": restaurant,
            "catalogue_name": R[restaurant]["name"],
            "dishes": allowed,
        }


class Party(BaseModel):
    code: str = Field(min_length=40, max_length=50)
    action: str = "view"


@router.post("/api/party")
def party(data: Party):
    from experience import optimize, preferences, Meal

    with db() as c:
        key = digest(data.code)
        entry = c.execute(
            "SELECT * FROM invites WHERE hash=? AND expires>?", (key, time.time())
        ).fetchone()
        if not entry:
            raise HTTPException(410, "Invitation ended")
        owner = entry["owner"]
        host = owner == uid.get()
        row = c.execute("SELECT * FROM users WHERE id=?", (owner,)).fetchone()
        p = Profile.model_validate_json(row["profile"])
        cart = json.loads(row["cart"])
        if data.action == "leave":
            if host:
                raise HTTPException(400, "Use stop sharing instead")
            for x in c.execute(
                "SELECT dish FROM contributions WHERE invite=? AND guest=?",
                (key, uid.get()),
            ):
                i = x["dish"]
                if i in cart:
                    cart[i] -= 1
                    if not cart[i]:
                        del cart[i]
            c.execute(
                "DELETE FROM contributions WHERE invite=? AND guest=?", (key, uid.get())
            )
            c.execute(
                "UPDATE users SET cart=?,revision=revision+1,ticket=NULL WHERE id=?",
                (json.dumps(cart), owner),
            )
            return {}
        people = {}
        own = cart.copy()
        guests = []
        for x in c.execute(
            "SELECT guest,dish,profile FROM contributions JOIN users ON guest=id WHERE invite=? ORDER BY guest,dish",
            (key,),
        ):
            if x["guest"] not in people:
                people[x["guest"]] = {}
                guests.append(Profile.model_validate_json(x["profile"]))
            i = x["dish"]
            people[x["guest"]][i] = 1
            own[i] -= 1
            if not own[i]:
                del own[i]
        if data.action == "plan":
            if not host:
                raise HTTPException(403, "Host only")
            if len(people) >= 12:
                raise HTTPException(400, "Planner supports up to 12 people")
            return optimize(
                p,
                {},
                Meal(
                    people=len(people) + 1,
                    budget=p.budget,
                    restaurant=entry["restaurant"],
                ),
                preferences(c),
                guests,
            )
        people[owner] = own
        summary = []
        for index, (k, items) in enumerate(people.items()):
            summary.append(
                dict(
                    name="Host" if k == owner else "Guest " + str(index + 1),
                    mine=k == uid.get(),
                    items=[str(n) + " × " + D[i]["name"] for i, n in items.items()],
                    cost=sum(D[i]["price"] * n for i, n in items.items()),
                )
            )
        return dict(
            people=summary,
            total=sum(i["cost"] for i in summary),
            budget=p.budget,
            expires=entry["expires"],
            host=host,
        )
