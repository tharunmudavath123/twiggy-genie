"""Optional model extracts parameters. No credentials, receipts or catalogue prose enter the prompt."""

import os, json, asyncio, time
from typing import Literal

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


async def extract(text, emit):
    started = time.monotonic()
    key = os.getenv("LLM_API_KEY")
    if not key:
        return Intent()
    url = os.getenv("LLM_URL", "https://api.openai.com/v1/chat/completions")
    model = os.getenv("LLM_MODEL", "gpt-4.1-mini")
    spec = {
        "name": "find_food",
        "description": "Extract only explicit food preferences from the latest request. Translate to English. Omit unspecified fields.",
        "parameters": Intent.model_json_schema(),
    }
    payload = {
        "model": model,
        "stream": True,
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
    try:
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
                                if pieces > 512:
                                    raise ValueError()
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
            "LLM_INPUT_PER_M" in os.environ
            and "LLM_OUTPUT_PER_M" in os.environ
            and "prompt_tokens" in usage
            and "completion_tokens" in usage
        ):
            price = (
                usage["prompt_tokens"] * float(os.environ["LLM_INPUT_PER_M"])
                + usage["completion_tokens"] * float(os.environ["LLM_OUTPUT_PER_M"])
            ) / 1e6
        await emit(
            {
                "planner": "model",
                "provider_ms": round(1000 * (time.monotonic() - started)),
                "attempts": 1,
                "usd": price,
                "input_tokens": usage.get("prompt_tokens"),
                "output_tokens": usage.get("completion_tokens"),
            }
        )
        return plan
    except (
        TimeoutError,
        AttributeError,
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
    ) as err:
        reason = (
            "http_" + str(err.response.status_code)
            if isinstance(err, httpx.HTTPStatusError)
            else type(err).__name__
        )
        await emit(
            {
                "planner": "fallback",
                "reason": reason,
                "usd": None,
                "attempts": 1,
                "provider_ms": round(1000 * (time.monotonic() - started)),
            }
        )
        return Intent()
