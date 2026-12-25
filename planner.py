"""Optional model extracts parameters. No credentials, receipts or catalogue prose enter the prompt."""

import os, json, asyncio, time
from typing import Literal

import random
from email.utils import parsedate_to_datetime
import httpx
from pydantic import BaseModel, ConfigDict, Field


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field("", max_length=70)
    cuisine: Literal[
        "",
        "North Indian",
        "South Indian",
        "Biryani",
        "Seafood",
        "Healthy",
        "Chinese",
        "Street Food",
        "Desserts",
    ] = ""
    servings: int = Field(1, ge=1, le=99)
    cap: int | None = Field(None, ge=1, le=100000)
    minutes: int | None = Field(None, ge=1, le=300)
    spice: Literal["any", "mild", "hot"] = "any"
    diet: Literal["any", "veg", "jain", "eggetarian"] = "any"
    exclude: list[
        Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
    ] = []
    clarify: bool = False


async def attempt(text, emit, url, model, key, price_prefix):
    spec = {
        "name": "find_food",
        "description": "Extract only explicit food preferences from the latest request. Translate to English. Omit unspecified fields.",
        "parameters": Intent.model_json_schema(),
    }
    payload = {
        "model": model,
        "stream": True,
        "max_tokens": int(os.getenv("LLM_MAX_TOKENS", "768")),
        "messages": [
            {
                "role": "system",
                "content": "Parse English, Hindi, Hinglish and Telugu food requests. Use previous filters only to resolve references. Use cap only for explicit money amounts. A person count is servings, never cap or minutes. Omit absent fields. Never guess serving count or food names. query is a short English dish name only, never a restaurant or adjective. A cuisine or any explicit food constraint alone is sufficient. For generic food requests leave query empty and clarify false. For vague or non-food input set clarify. Exclude allergens only when the user wants to avoid them. No actions.",
            },
            {"role": "user", "content": text},
        ],
        "tools": [{"type": "function", "function": spec}],
        "tool_choice": {"type": "function", "function": {"name": "find_food"}},
    }
    async with asyncio.timeout(14), httpx.AsyncClient(timeout=10) as c:
        async with c.stream(
            "POST", url, json=payload, headers={"Authorization": "Bearer " + key}
        ) as r:
            r.raise_for_status()
            if "event-stream" in r.headers.get("content-type", ""):
                fn = {"name": "", "arguments": ""}
                data = {}
                pieces = 0
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    packet = json.loads(raw)
                    usage = packet.get("usage") or (packet.get("x_groq") or {}).get(
                        "usage"
                    )
                    if usage:
                        data["usage"] = usage
                    for choice in packet.get("choices", []):
                        for part in choice.get("delta", {}).get("tool_calls", []):
                            if part.get("index", 0) != 0:
                                raise ValueError()
                            fragment = part.get("function", {})
                            for k in fn:
                                fn[k] += fragment.get(k) or ""
                            pieces += 1
                            if pieces > 1024 or len(fn["arguments"]) > 8192:
                                raise ValueError()
                            if pieces == 1 or pieces % 12 == 0:
                                await emit({"intent_chunks": pieces})
            else:
                data = json.loads(await r.aread())
                fn = data["choices"][0]["message"]["tool_calls"][0]["function"]
    if fn["name"] != "find_food":
        raise ValueError()
    plan = Intent.model_validate_json(fn["arguments"])
    usage = data.get("usage") or {}
    price = None
    if (
        price_prefix + "INPUT_PER_M" in os.environ
        and price_prefix + "OUTPUT_PER_M" in os.environ
        and "prompt_tokens" in usage
        and "completion_tokens" in usage
    ):
        price = (
            usage["prompt_tokens"] * float(os.environ[price_prefix + "INPUT_PER_M"])
            + usage["completion_tokens"]
            * float(os.environ[price_prefix + "OUTPUT_PER_M"])
        ) / 1e6
    return plan, {
        "planner": "model",
        "model": model,
        "usd": price,
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
    }


# One event loop per service process. Keep only currently executing parses.
_pending: dict = {}
_next: dict = {}


def retry_after(response):
    value = response.headers.get("retry-after", "")
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return 0.0


async def schedule(text, emit, providers):
    start = time.monotonic()
    event = None
    reasons = []
    attempts = 0
    deadline = start + float(os.getenv("LLM_DEADLINE", "12"))
    for round_no in range(3):
        url, model, key, prefix = providers[round_no % len(providers)]
        slot = (url, model)
        now = time.monotonic()
        delay = max(0.0, _next.get(slot, 0) - now)
        if round_no:
            delay = max(delay, random.uniform(0.15, 0.35) * 2 ** (round_no - 1))
        if now + delay >= deadline:
            reasons.append("provider_cooldown" if delay else "deadline")
            continue
        _next[slot] = now + delay + max(0.0, float(os.getenv("LLM_INTERVAL", "0.35")))
        await asyncio.sleep(delay)
        # A different in-flight request may have received a 429 while we waited.
        if _next.get(("cooldown", slot), 0) > time.monotonic():
            reasons.append("provider_cooldown")
            continue
        attempts += 1
        try:
            async with asyncio.timeout(max(0.01, deadline - time.monotonic())):
                plan, event = await attempt(text, emit, url, model, key, prefix)
            if reasons:
                event["prior_errors"] = reasons
                event["usd"] = None
            break
        except (
            TimeoutError,
            AttributeError,
            httpx.HTTPError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
        ) as err:
            code = (
                err.response.status_code
                if isinstance(err, httpx.HTTPStatusError)
                else None
            )
            reasons.append(f"http_{code}" if code else type(err).__name__)
            if code in (429, 503):
                until = time.monotonic() + max(
                    retry_after(err.response), 0.25 * 2**round_no
                )
                _next[("cooldown", slot)] = max(until, _next.get(("cooldown", slot), 0))
                _next[slot] = max(until, _next[slot])
            if code not in (408, 429, 500, 502, 503, 504) and not isinstance(
                err, (TimeoutError, httpx.TransportError)
            ):
                if len(providers) == 1 or round_no:
                    break
            continue
    if event is None:
        plan = Intent()
        event = {
            "planner": "fallback",
            "reason": reasons[0],
            "errors": reasons,
            "usd": None,
        }
    event.update(
        attempts=attempts, provider_ms=round(1000 * (time.monotonic() - start))
    )
    return plan, event


async def extract(text, emit):
    key = os.getenv("LLM_API_KEY")
    if not key:
        return Intent()
    url = os.getenv("LLM_URL") or "https://api.openai.com/v1/chat/completions"
    primary = (url, os.getenv("LLM_MODEL", "gpt-4.1-mini"), key, "LLM_")
    providers = [primary]
    secondary = os.getenv("LLM_SECONDARY_MODEL")
    if secondary:
        endpoint = os.getenv("LLM_SECONDARY_URL") or url
        secret = os.getenv("LLM_SECONDARY_KEY") or (key if endpoint == url else "")
        if secret:
            providers.append((endpoint, secondary, secret, "LLM_SECONDARY_"))
    identity = (asyncio.get_running_loop(), tuple(providers), text)
    task = _pending.get(identity)
    shared = task is not None
    if task is None:
        task = asyncio.create_task(schedule(text, emit, providers))
        _pending[identity] = task
        task.add_done_callback(lambda _: _pending.pop(identity, None))
    plan, event = await asyncio.shield(task)
    if shared:
        event = dict(
            event, shared=True, attempts=0, input_tokens=0, output_tokens=0, usd=0
        )
    await emit(event)
    return plan.model_copy(deep=True)
