import asyncio
import logging
from commerce import tick, D, R
import hashlib
import json
import os
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field

from agent import respond
from usage import usage_details
from storefront import display
from speech import (
    router as speech_router,
    VoiceTurn,
    voice_command,
    warm_speech,
    challenge,
    MAX_BYTES,
)
from storage import pool
from commerce import STEP
from commerce import Profile, account, db, digest, mcp, nonce, track_order, uid
from groups import router

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async def cleanup():
        while True:
            with db() as c:
                c.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
                c.execute("DELETE FROM invites WHERE expires<=?", (time.time(),))
                c.execute(
                    "DELETE FROM contributions WHERE invite NOT IN (SELECT hash FROM invites)"
                )
                c.execute(
                    "DELETE FROM transcript WHERE session_hash NOT IN (SELECT hash FROM sessions)"
                )
                c.execute(
                    "DELETE FROM conversations WHERE session_hash NOT IN (SELECT hash FROM sessions)"
                )
                active = {r[0] for r in c.execute("SELECT hash FROM sessions")}
            for k in list(locks):
                if k not in active and not locks[k].locked():
                    states.pop(k, None)
                    locks.pop(k, None)
            await asyncio.sleep(300)

    async def simulate():
        while True:
            await asyncio.to_thread(tick)
            await asyncio.sleep(1)

    async with mcp.session_manager.run():
        warmup = asyncio.create_task(warm_speech())
        clock = asyncio.create_task(simulate())
        task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            warmup.cancel()
            clock.cancel()
            if pool:
                pool.close()
            task.cancel()


app = FastAPI(lifespan=lifespan)


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=160, pattern=r"^\S+@\S+$")
    password: str = Field(min_length=8, max_length=256)


class Registration(Credentials):
    profile: Profile


def password(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=salt.encode(), n=32768, r=8, p=1, maxmem=67108864
    ).hex()


def issue(c, user):
    token = nonce()
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)", (digest(token), user, time.time() + 86400)
    )
    return {"token": token}


def create(p, email=None, pw=None):
    with db() as c:
        if (
            email
            and c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone()
        ):
            raise HTTPException(409, "Email already registered")
        return issue(
            c,
            c.execute(
                "INSERT INTO users(profile,email,password) VALUES(?,?,?) RETURNING id",
                (p.model_dump_json(), email, pw),
            ).fetchone()[0],
        )


@app.post("/api/eval/token")
def token(p: Profile):
    return create(p)


@app.post("/api/signup")
def signup(data: Registration):
    salt = nonce()
    return create(
        data.profile, data.email.lower(), salt + ":" + password(data.password, salt)
    )


@app.post("/api/login")
def login(data: Credentials):
    with db() as c:
        row = c.execute(
            "SELECT * FROM users WHERE email=?", (data.email.lower(),)
        ).fetchone()
    salt, pw = row["password"].split(":") if row else (nonce(), "")
    if not secrets.compare_digest(password(data.password, salt), pw):
        raise HTTPException(401, "Invalid credentials")
    with db() as c:
        return issue(c, row["id"])


@app.get("/")
def index():
    return FileResponse("index.html")


@app.get("/api/profile")
def profile():
    with db() as c:
        return account(c)[1]


@app.put("/api/profile")
def update(p: Profile, request: Request):
    states.pop(digest(request.state.token), None)
    with db() as c:
        c.execute(
            "DELETE FROM conversations WHERE session_hash=?",
            (digest(request.state.token),),
        )
        c.execute("DELETE FROM invites WHERE owner=?", (uid.get(),))
        c.execute(
            "UPDATE users SET profile=?,cart='{}',ticket=NULL,revision=revision+1 WHERE id=?",
            (p.model_dump_json(), uid.get()),
        )
    return p


@app.post("/api/logout")
def logout(request: Request):
    with db() as c:
        c.execute("DELETE FROM sessions WHERE hash=?", (digest(request.state.token),))
    return {}


@app.post("/api/tools/{name}")
async def commerce_api(name: str, args: dict):
    try:
        if name == "search_restaurants":
            args.setdefault("min_spice", 0)
        _, structured = await mcp.call_tool(name, args)
        return display(structured)
    except Exception as e:
        message = str(e).split(": ", 1)[-1]
        code = message.partition(":")[0]
        if not code.isupper() or len(code) > 40:
            code = "INVALID_REQUEST"
        return JSONResponse(
            {
                "code": code,
                "detail": message
                if code != "INVALID_REQUEST"
                else "Check the tool and its arguments.",
            },
            400,
        )


app.include_router(speech_router)


class Message(BaseModel):
    voice: VoiceTurn | None = None
    approval: str | None = Field(None, max_length=64)
    text: str = Field(min_length=1, max_length=600)


from experience import states, locks, preferences, router as experience_router

app.include_router(experience_router)


@app.post("/api/chat")
async def chat(msg: Message, request: Request):
    queue = asyncio.Queue()

    async def run():
        key = digest(request.state.token)
        async with locks.setdefault(key, asyncio.Lock()):
            with db() as c:
                if key not in states:
                    saved = c.execute(
                        "SELECT context FROM conversations WHERE session_hash=?", (key,)
                    ).fetchone()
                    states[key] = json.loads(saved[0]) if saved else {}
                state = states[key]
                state.setdefault("phase", "IDLE")
                state["taste"] = preferences(c)
                state["_profile"] = account(c)[1].model_dump(
                    include={"diet", "allergens", "city", "lat", "lng"}
                )
            calls = 0
            began = time.monotonic()
            resolution = None
            label = msg.text
            if msg.voice and msg.voice.source == "card":
                dish = next(
                    (
                        d
                        for d in state.get("options", [])
                        if "pick " + d["id"].lower() == msg.text.lower()
                    ),
                    None,
                )
                label = "Add " + dish["name"] if dish else "Review dish"

            try:
                from contextlib import AsyncExitStack

                async with AsyncExitStack() as stack:
                    session = None

                    async def call(name, **args):
                        nonlocal calls, session, resolution
                        if name != "view_cart" and resolution is None:
                            resolution = (time.monotonic() - began) * 1000
                        if (
                            msg.voice
                            and (
                                name == "place_order"
                                or args.get("previous_confirmation_id")
                            )
                            and not voice_authorized
                        ):
                            raise ValueError("Use the current preview to approve.")
                        if session is None:
                            client = await stack.enter_async_context(
                                httpx.AsyncClient(
                                    transport=httpx.ASGITransport(app=app),
                                    trust_env=False,
                                    headers={
                                        "Authorization": "Bearer " + request.state.token
                                    },
                                )
                            )
                            read, write, _ = await stack.enter_async_context(
                                streamable_http_client(
                                    "http://localhost:8000/mcp", http_client=client
                                )
                            )
                            session = await stack.enter_async_context(
                                ClientSession(read, write)
                            )
                            await session.initialize()
                        calls += 1
                        if calls > 8:
                            raise ValueError(
                                "Too many steps. Please try a simpler request."
                            )
                        if name == "search_restaurants":
                            args.setdefault("min_spice", 0)
                        started = time.monotonic()
                        public = {
                            k: v
                            for k, v in args.items()
                            if k
                            in {
                                "dish_id",
                                "quantity",
                                "mode",
                                "max_price",
                                "max_eta",
                                "min_spice",
                                "revision",
                                "restaurant_id",
                            }
                        }
                        await queue.put({"tool": name, "input": public})
                        r = await session.call_tool(name, args)
                        data = r.structuredContent or {}
                        evidence = {
                            k: data[k]
                            for k in (
                                "total",
                                "status",
                                "eta_minutes",
                                "revision",
                                "checks",
                                "requires_second_confirmation",
                            )
                            if k in data
                        }
                        if "dishes" in data:
                            evidence["matches_returned"] = len(data["dishes"])
                        event = {
                            "finished": name,
                            "ok": not r.isError,
                            "ms": round((time.monotonic() - started) * 1000),
                            "output": evidence,
                        }
                        await queue.put(event)
                        logging.info(json.dumps(event))
                        if r.isError:
                            raise ValueError(r.content[0].text.split(": ", 1)[-1])
                        return display(r.structuredContent)

                    try:
                        if msg.approval and msg.approval != digest(
                            (state.get("ticket") or {}).get("confirmation_id", "")
                        ):
                            raise ValueError(
                                "This approval is outdated. Review your cart again."
                            )
                        command = voice_command(msg, state)
                        voice_authorized = bool(
                            msg.voice
                            and command == "yes"
                            and msg.voice.awaiting
                            and msg.approval
                            and (
                                msg.voice.source == "button"
                                or msg.text.lower()
                                .strip()
                                .startswith(("confirm ", "पुष्टि ", "ఖరారు "))
                            )
                        )
                        state["previous_intent"] = state.get("intent", "")
                        state["intent"] = (
                            label if voice_authorized is False else "Confirm preview"
                        )
                        reply = await respond(
                            command, call, state, queue.put, voice=bool(msg.voice)
                        )
                    except ValueError as e:
                        reply = str(e)
                with db() as c:
                    row = c.execute(
                        "SELECT entries FROM transcript WHERE session_hash=?", (key,)
                    ).fetchone()
                    history = json.loads(row[0]) if row else []
                    # Never persist raw checkout capabilities. Restart requires a new preview.
                    snapshot = {
                        k: v
                        for k, v in state.items()
                        if k not in ("ticket", "_challenge", "taste", "_profile")
                    }
                    if snapshot.get("phase") == "AWAITING_CONFIRMATION":
                        snapshot["phase"] = "IDLE"
                    c.execute(
                        "INSERT INTO conversations VALUES(?,?) ON CONFLICT(session_hash) DO UPDATE SET context=excluded.context",
                        (key, json.dumps(snapshot)),
                    )
                    history.append(
                        {
                            "question": "Confirm preview"
                            if msg.voice
                            and msg.approval
                            and msg.text.lower().startswith(
                                ("confirm ", "पुष्टि ", "ఖరారు ")
                            )
                            else label,
                            "answer": reply,
                        }
                    )
                    c.execute(
                        "INSERT INTO transcript VALUES(?,?) ON CONFLICT(session_hash) DO UPDATE SET entries=excluded.entries",
                        (key, json.dumps(history[-15:])),
                    )
                ticket = state.get("ticket")
                await queue.put(
                    {
                        "summary": {
                            k: v for k, v in ticket.items() if k != "confirmation_id"
                        }
                        if ticket
                        else None,
                        "text": reply,
                        "phase": state.get("phase", "IDLE"),
                        **({
                            "voice_choices": state.get("options", [])[:3],
                            "voice_edit": "cart_action" in state,
                        } if msg.voice and state.get("phase") in (
                            "AWAITING_SELECTION", "AWAITING_CLARIFICATION"
                        ) and not ticket and not state.get("meal_choices") else {}),
                        "intent_ms": state.get("intent_ms"),
                        "requested": state.get("requested", ""),
                        "resolution_ms": round(
                            resolution
                            if resolution is not None
                            else (time.monotonic() - began) * 1000,
                            2,
                        ),
                        "challenge": challenge(state) if msg.voice else None,
                        "approval": digest(ticket["confirmation_id"])
                        if ticket
                        else None,
                        "preview": (state.get("ticket") or {}).get("revision"),
                        "eta_limit": state.get("filters", {}).get("max_eta"),
                        "cap": state.get("cap"),
                    }
                )
            except Exception:
                logging.exception("MCP session failed")
                await queue.put(
                    {"text": "Tool connection failed. Please review your cart."}
                )
            finally:
                await queue.put(None)

    async def stream():
        yield json.dumps({"progress": "Checking your request…"}) + "\n"
        task = asyncio.create_task(run())
        try:
            while (event := await queue.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/api/events")
async def events(request: Request):
    async def stream():
        last = None
        revision = None
        while True:
            with db() as c:
                if not c.execute(
                    "SELECT 1 FROM sessions WHERE hash=? AND expires>?",
                    (digest(request.state.token), time.time()),
                ).fetchone():
                    return
                current = account(c)[0]["revision"]
            if revision != current:
                revision = current
                yield "data: " + json.dumps({"revision": current}) + "\n\n"
            try:
                o = track_order()
                if (o.order_id, o.status) != last:
                    last = o.order_id, o.status
                    yield (
                        "data: "
                        + json.dumps(
                            [
                                *last,
                                [e.model_dump() for e in o.events],
                                o.events[0].at + 4 * STEP,
                                o.cart.total,
                            ]
                        )
                        + "\n\n"
                    )
            except ValueError:
                pass
            yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")


app.include_router(router)


class Assets(StaticFiles):
    async def get_response(self, path, scope):
        result = await super().get_response(path, scope)
        result.headers["Cache-Control"] = (
            "public, max-age=604800"
            if path.endswith((".webp", ".woff2"))
            else "no-cache"
        )
        return result


app.mount("/assets", Assets(directory="assets"), name="assets")


@app.get("/readyz")
def ready():
    with db() as c:
        c.execute("SELECT 1 FROM events LIMIT 1")
    return {
        "restaurants": len(R),
        "dishes": len(D),
        "release": os.getenv("RENDER_GIT_COMMIT", "genie-4")[:12],
        "storage": "postgres" if pool else "sqlite",
    }


@app.get("/health")
@app.get("/api/health")
def liveness():
    return {"status": "ok"}


@app.get("/healthz")
def health():
    with db() as c:
        c.execute("SELECT 1")
    return {"status": "ok", "model_configured": bool(os.getenv("LLM_API_KEY"))}


@app.get("/api/evidence/{kind}")
def evidence(kind: str):
    if kind not in (
        "results",
        "hosted",
        "local-v3",
        "hosted-v3",
        "local-final",
        "hosted-final",
        "voice-stage",
    ):
        raise HTTPException(404, "Unknown run")
    data = json.loads(Path(kind + ".json").read_text())
    data["summary"]["usage"] = usage_details(data["results"])
    tasks = json.loads(Path("data/intents.json").read_text())
    for row, case in zip(data["results"], tasks, strict=True):
        row.update(text=case["text"], expect=case["expect"])
    return data


@app.get("/api/report")
def report(kind: str = "voice-stage"):
    """Recorded benchmark, defaulting to the same run as Evaluation Studio."""
    if kind not in ("voice-stage", "hosted-final", "local-final"):
        raise HTTPException(404, "Unknown run")
    data = json.loads(Path(kind + ".json").read_text())
    return dict(data["summary"], run=kind, recorded=True,
                usage=usage_details(data["results"]))


@app.get("/api/history")
def history():
    with db() as c:
        ids = c.execute(
            "SELECT id FROM orders WHERE user=? ORDER BY created DESC LIMIT 8",
            (uid.get(),),
        ).fetchall()
    return [display(track_order(row["id"]).model_dump()) for row in ids]


windows = defaultdict(deque)


def limited(scope):
    path = scope["path"]
    if path not in (
        "/api/speech/transcribe",
        "/api/speech/speak",
        "/api/speech/offline",
        "/api/login",
        "/api/signup",
        "/api/eval/token",
        "/api/chat",
        "/api/group",
        "/api/plans",
        "/api/party",
        "/api/discovery",
    ):
        return False
    key = ((scope.get("client") or ["unknown"])[0], path)
    now = time.monotonic()
    if len(windows) > 4096:
        for old in list(windows):
            if not windows[old] or windows[old][-1] < now - 60:
                del windows[old]
    q = windows[key]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= (12 if path in ("/api/login", "/api/signup") else 120):
        return True
    q.append(now)
    return False


app.mount("/", remote)


class Auth:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            length = Request(scope).headers.get("content-length", "0")
            if (
                not length.isdigit()
                or len(length) > 10
                or int(length)
                > (MAX_BYTES if scope["path"] == "/api/speech/transcribe" else 65536)
            ):
                return await JSONResponse({"code": "BODY_TOO_LARGE"}, 413)(
                    scope, receive, send
                )
        if scope["type"] == "http" and limited(scope):
            return await JSONResponse(
                {"detail": "Slow down and try again in a minute."}, 429
            )(scope, receive, send)
        if (
            scope["type"] != "http"
            or scope["path"].startswith("/assets/")
            or scope["path"]
            in (
                "/health",
                "/api/health",
                "/healthz",
                "/readyz",
                "/",
                "/api/signup",
                "/api/login",
                "/api/eval/token",
                "/docs",
                "/openapi.json",
            )
        ):
            return await self.inner(scope, receive, send)
        auth = Request(scope).headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else ""
        with db() as c:
            row = c.execute(
                "SELECT user FROM sessions WHERE hash=? AND expires>?",
                (digest(token), time.time()),
            ).fetchone()
        if not row:
            return await JSONResponse(
                {"code": "UNAUTHORIZED", "detail": "Bearer token required"},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
        reset = uid.set(row[0])
        scope.setdefault("state", {})["token"] = token
        started = time.monotonic()
        trace = secrets.token_hex(8)

        async def traced(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).append(
                    (b"x-request-id", trace.encode())
                )
                logging.info(
                    json.dumps(
                        {
                            "trace": trace,
                            "route": scope["path"]
                            if scope["path"] in ("/mcp", "/api/chat", "/api/events")
                            else "api",
                            "status": message["status"],
                            "headers_ms": round(1000 * (time.monotonic() - started)),
                        }
                    )
                )
            await send(message)

        try:
            await self.inner(scope, receive, traced)
        finally:
            uid.reset(reset)


compressed = GZipMiddleware(app, minimum_size=1300, compresslevel=4)
original_app = app


async def compress_reads(scope, receive, send):
    handler = (
        compressed
        if scope["type"] == "http"
        and scope["path"]
        in (
            "/",
            "/api/discovery",
            "/api/plans",
            "/api/evidence/local-final",
            "/api/evidence/hosted-final",
            "/api/evidence/results",
            "/api/evidence/hosted",
            "/api/evidence/hosted-v3",
            "/api/evidence/local-v3",
            "/assets/ui.js",
            "/assets/voice.css",
            "/assets/voice.js",
            "/api/evidence/voice-stage",
            "/api/tools/search_restaurants",
            "/assets/explore.js",
            "/assets/style.css",
            "/assets/explore.css",
            "/assets/lab.js",
        )
        else original_app
    )
    await handler(scope, receive, send)


app = Auth(compress_reads)
