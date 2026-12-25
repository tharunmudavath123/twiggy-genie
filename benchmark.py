"""Disposable benchmark against an already running local development service."""

import httpx, time, statistics

base = "http://127.0.0.1:8000"
with httpx.Client(base_url=base, trust_env=False) as c:
    token = c.post(
        "/api/eval/token", json=dict(city="Bengaluru", diet="veg", allergens=["peanut"])
    ).json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    for path, payload in [
        ("/api/tools/search_restaurants", {"limit": 12}),
        ("/api/tools/get_menu", {"restaurant_id": "R001"}),
        ("/api/tools/view_cart", {}),
        ("/api/discovery", None),
        ("/api/plans", {"people": 2}),
    ]:
        times = []
        for _ in range(51):
            start = time.perf_counter()
            r = c.get(path) if payload is None else c.post(path, json=payload)
            r.raise_for_status()
            times.append(1000 * (time.perf_counter() - start))
        print(
            path,
            "first / median / p95 ms",
            round(times[0], 2),
            round(statistics.median(times[1:]), 2),
            round(sorted(times[1:])[47], 2),
        )
