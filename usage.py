"""Account for recorded provider usage without treating missing values as zero."""


def usage_details(rows):
    events = [e for row in rows for e in row["trace"]
              if e.get("planner") in ("model", "fallback")]
    counted = [e for e in events if e.get("input_tokens") is not None
               and e.get("output_tokens") is not None]
    priced = [e["usd"] for e in events if e.get("usd") is not None]
    return {
        "planner_events": len(events),
        "events_with_tokens": len(counted),
        "events_with_cost": len(priced),
        "known_input_tokens": sum(e["input_tokens"] for e in counted),
        "known_output_tokens": sum(e["output_tokens"] for e in counted),
        "known_usd": sum(priced) if priced or not events else None,
        "token_coverage": "complete" if len(counted) == len(events) else "partial" if counted else "unavailable",
        "cost_coverage": "complete" if len(priced) == len(events) else "partial" if priced else "unavailable",
    }
