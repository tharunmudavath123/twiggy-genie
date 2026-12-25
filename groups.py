"""Short-lived, add-only capability. Never expose another user's receipt or profile."""

import json
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from commerce import D, Profile, R, account, db, digest, nonce, quote, safe, uid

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
            "INSERT OR REPLACE INTO invites VALUES(?,?,?,?)",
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
            if not any(d["id"] == data.dish_id for d in allowed):
                raise HTTPException(400, "This dish is unavailable.")
            if not c.execute(
                "INSERT OR IGNORE INTO contributions VALUES(?,?,?)",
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
        return {"restaurant": R[restaurant]["name"], "dishes": allowed}
