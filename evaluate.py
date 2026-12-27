"""Black-box evaluation. Uses fresh disposable accounts and simulated orders."""

import json, csv, math
from collections import Counter
from datetime import datetime, timezone
import os, subprocess, tempfile
import statistics
import time
from pathlib import Path

import httpx
from usage import usage_details


def load(name):
    return json.loads(Path("data", name + ".json").read_text(encoding="utf-8"))


catalog = {d["id"]: d for d in load("dishes")}
shops = {r["id"]: r for r in load("restaurants")}


def run(case):
    p = case["profile"]
    expected = case["expect"]
    text = case["text"].lower()
    base = os.getenv("EVAL_BASE", "http://127.0.0.1:8000").rstrip("/")
    c = httpx.Client(base_url=base, trust_env=base.startswith("https://"), timeout=90)
    traces = []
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
        traces.extend(
            {k: v for k, v in event.items() if k not in ("text", "intent_chunks")}
            for event in events
            if any(k in event for k in ("tool", "finished", "planner", "choice"))
        )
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
        response=reply,
        quantity=[x["quantity"] for x in lines],
        success=bool(ok and not violations),
        reason=reason,
        violations=violations,
        ms=round(latency),
        calls=len(calls),
        usd=cost,
        planner=modes or ["local"],
        trace=traces,
        dishes=[x["id"] for x in lines],
        total=cart["total"],
        input_tokens=sum(e["input_tokens"] for e in traces if "planner" in e)
        if all(e.get("input_tokens") is not None for e in traces if "planner" in e)
        else None,
        output_tokens=sum(e["output_tokens"] for e in traces if "planner" in e)
        if all(e.get("output_tokens") is not None for e in traces if "planner" in e)
        else None,
    )


def release():
    configured = os.getenv("BENCH_RELEASE") or os.getenv("GITHUB_SHA")
    if configured:
        return configured[:12]
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unversioned"


def publish(target, report):
    rows = report["results"]
    if [r["id"] for r in rows] != [r["id"] for r in load("intents")]:
        raise ValueError("Incomplete report")
    with tempfile.NamedTemporaryFile(dir=target.parent, mode="w", delete=False) as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    os.chmod(f.name, 0o644)
    os.replace(f.name, target)


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    rows = []
    pool = ThreadPoolExecutor(max_workers=int(os.getenv("EVAL_WORKERS", "1")))
    for row in pool.map(run, load("intents")):
        rows.append(row)
        if not row["success"]:
            print(row, flush=True)
    summary = dict(
        tasks=len(rows),
        completed_utc=datetime.now(timezone.utc).isoformat(),
        release=release(),
        passed=sum(r["success"] for r in rows),
        constraint_violations=sum(len(r["violations"]) for r in rows),
        average_calls=round(statistics.mean(r["calls"] for r in rows), 2),
        average_ms=round(statistics.mean(r["ms"] for r in rows), 1),
        total_inference_usd=sum(r["usd"] for r in rows)
        if all(r["usd"] is not None for r in rows)
        else None,
    )
    n = len(rows)
    times = sorted(r["ms"] for r in rows)
    summary.update(
        success_rate=summary["passed"] / n,
        p50_ms=statistics.median(times),
        p95_ms=times[math.ceil(n * 0.95) - 1],
        constraint_violation_rate=sum(bool(r["violations"]) for r in rows) / n,
        no_premature_order_rate=sum(
            "premature order" not in r["violations"] for r in rows
        )
        / n,
        confirmed_receipts=sum(
            r["success"] and r["reason"] == "approved checkout" for r in rows
        ),
        model_tasks=sum("model" in r["planner"] for r in rows),
        fallback_tasks=sum("fallback" in r["planner"] for r in rows),
    )
    for k in ["allergen", "diet", "budget"]:
        summary[k + "_violation_rate"] = sum(k in r["violations"] for r in rows) / n
    for k in ["input_tokens", "output_tokens"]:
        summary[k] = (
            sum(r[k] for r in rows) if all(r[k] is not None for r in rows) else None
        )
    summary["usage"] = usage_details(rows)
    print(summary)
    hosted = os.getenv("EVAL_BASE", "").startswith("https://")
    out = Path(
        os.getenv("REPORT", "hosted-final.json" if hosted else "local-final.json")
    )
    if out.name in ("hosted-final.json", "local-final.json"):
        if hosted != (out.name == "hosted-final.json"):
            raise ValueError("Report destination does not match target")
        if hosted and not os.getenv("BENCH_RELEASE"):
            raise ValueError(
                "Set BENCH_RELEASE to the deployed commit before publishing hosted results"
            )
        if summary["release"] == "unversioned":
            raise ValueError("Set BENCH_RELEASE or choose a separate REPORT path")
    with out.with_suffix(".csv").open("w") as f:
        writer = csv.DictWriter(
            f, fieldnames=[k for k in rows[0] if k != "trace"], extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
    failures = Counter(r["reason"] for r in rows if not r["success"])
    out.with_suffix(".md").write_text(
        "# Sample evaluation\n\n|Metric|Value|\n|---|---|\n"
        + "".join(f"|{k}|{v}|\n" for k, v in summary.items())
        + "\n## Failures\n\n"
        + "".join(f"- {k} ({v})\n" for k, v in failures.items())
    )

    publish(out, dict(summary=summary, results=rows))
