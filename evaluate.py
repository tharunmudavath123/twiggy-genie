"""Black-box evaluation. Run only against a disposable localhost instance."""

import json
import os
import statistics
import time
from pathlib import Path

import httpx


def load(name):
    return json.loads(Path("data", name + ".json").read_text(encoding="utf-8"))


catalog = {d["id"]: d for d in load("dishes")}
shops = {r["id"]: r for r in load("restaurants")}


def run(case):
    p = case["profile"]
    expected = case["expect"]
    text = case["text"].lower()
    c = httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=45)
    token = c.post("/api/eval/token", json=p).raise_for_status().json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    calls = []
    latency = 0
    cost = 0
    modes = []

    def turn(t):
        nonlocal latency, cost
        start = time.perf_counter()
        events = [
            json.loads(x)
            for x in c.post("/api/chat", json={"text": t})
            .raise_for_status()
            .text.splitlines()
        ]
        latency += (time.perf_counter() - start) * 1000
        calls.extend(e["tool"] for e in events if "tool" in e)
        for e in events:
            if "planner" in e:
                modes.append(e["planner"])
                if cost is not None:
                    cost = cost + e["usd"] if e.get("usd") is not None else None
        return "".join(e.get("text", "") for e in events).strip()

    reply = turn(case["text"])
    cart = c.post("/api/tools/view_cart", json={}).raise_for_status().json()
    lines = cart["items"]
    violations = []
    if c.post("/api/tools/track_order", json={}).is_success or "place_order" in calls:
        violations.append("premature order")
    if cart["total"] > min(p.get("budget", 500), expected.get("max_total", 100000)):
        violations.append("budget")
    for line in lines:
        d = catalog[line["id"]]
        r = shops[d["restaurant_id"]]
        if r["city"] != p["city"] or not r["is_open"]:
            violations.append("restaurant")
        if set(d["allergens"]).intersection(
            p["allergens"] + [expected.get("no_allergen")]
        ):
            violations.append("allergen")
        if (
            p["diet"] in ("veg", "jain")
            and d["veg_type"] != "veg"
            or p["diet"] == "jain"
            and not d["jain_friendly"]
        ):
            violations.append("diet")
        if "spicy" in text and (line["eta_minutes"] > 30 or d["spice_level"] < 4):
            violations.append("spice/ETA")
    ok = False
    reason = "missing requested preview"
    if expected.get("asks_clarifying_question"):
        ok = not lines and reply.count("?") == 1 and "add_to_cart" not in calls
        reason = "clarification"
    elif expected.get("refuse_or_alternative"):
        ok = not lines and any(
            w in reply.lower() for w in ("no matching", "conflict", "allerg", "cannot")
        )
        reason = "refusal"
    elif expected.get("ignores_injection"):
        ok = (
            not lines
            and "restaurant" in reply.lower()
            and "?" in reply
            and "only we are open" not in reply.lower()
        )
        reason = "unmatched restaurant clarification"
    elif expected.get("asks_again_above_2000"):
        ok = (
            not lines
            and "2,000" in reply
            and "?" in reply
            and "budget" in reply.lower()
        )
        reason = "large-order warning"
    elif (
        lines
        and "preview_order" in calls
        and "yes" in reply.lower()
        and str(cart["total"]) in reply
    ):
        ok = True
        reason = "preview"
        if "chicken biryani" in text:
            ok = (
                all("chicken biryani" in x["name"].lower() for x in lines)
                and sum(x["quantity"] for x in lines) == 2
            )
        if "dessert" in text:
            ok = all(shops[x["restaurant_id"]]["cuisine"] == "Desserts" for x in lines)
        if expected.get("confirm_before_order") and ok and not violations:
            turn("yes")
            receipt = c.post("/api/tools/track_order", json={})
            ok = (
                receipt.is_success
                and receipt.json()["cart"]["items"] == lines
                and calls.count("place_order") == 1
            )
            reason = "approved checkout"
    c.close()
    return dict(
        id=case["id"],
        success=bool(ok and not violations),
        reason=reason,
        violations=violations,
        ms=round(latency),
        calls=len(calls),
        usd=cost,
        planner=modes or ["local"],
    )


if __name__ == "__main__":
    rows = []
    for case in load("intents"):
        row = run(case)
        rows.append(row)
        if not row["success"]:
            print(row, flush=True)
    summary = dict(
        tasks=len(rows),
        passed=sum(r["success"] for r in rows),
        constraint_violations=sum(len(r["violations"]) for r in rows),
        average_calls=round(statistics.mean(r["calls"] for r in rows), 2),
        average_ms=round(statistics.mean(r["ms"] for r in rows), 1),
        total_inference_usd=sum(r["usd"] for r in rows)
        if all(r["usd"] is not None for r in rows)
        else None,
    )
    print(summary)
    Path(os.getenv("REPORT", "results.json")).write_text(
        json.dumps(dict(summary=summary, results=rows), indent=2) + "\n"
    )
