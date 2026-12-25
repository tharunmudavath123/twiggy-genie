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
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field

from agent import respond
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
        clock = asyncio.create_task(simulate())
        task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            clock.cancel()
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
                "INSERT INTO users(profile,email,password) VALUES(?,?,?)",
                (p.model_dump_json(), email, pw),
            ).lastrowid,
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
        _, structured = await mcp.call_tool(name, args)
        return structured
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


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=600)


states = {}
locks = {}


@app.post("/api/chat")
async def chat(msg: Message, request: Request):
    queue = asyncio.Queue()

    async def run():
        key = digest(request.state.token)
        async with locks.setdefault(key, asyncio.Lock()):
            state = states.setdefault(key, {})
            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    headers={"Authorization": "Bearer " + request.state.token},
                ) as client:
                    async with streamable_http_client(
                        "http://localhost:8000/mcp", http_client=client
                    ) as (read, write, _):
                        async with ClientSession(read, write) as session:
                            await session.initialize()

                            async def call(name, **args):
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
                                    raise ValueError(
                                        r.content[0].text.split(": ", 1)[-1]
                                    )
                                return r.structuredContent

                            try:
                                reply = await respond(msg.text, call, state, queue.put)
                            except ValueError as e:
                                reply = str(e)
                await queue.put(
                    {
                        "text": reply,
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
        task = asyncio.create_task(run())
        try:
            while (event := await queue.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            await task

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
                        + json.dumps([*last, [e.model_dump() for e in o.events]])
                        + "\n\n"
                    )
            except ValueError:
                pass
            yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")


app.include_router(router)
app.mount("/assets", StaticFiles(directory="assets"), name="assets")


@app.get("/readyz")
def ready():
    with db() as c:
        c.execute("SELECT 1 FROM events LIMIT 1")
    return {"restaurants": len(R), "dishes": len(D), "release": "guarded-2"}


@app.get("/healthz")
def health():
    with db() as c:
        c.execute("SELECT 1")
    return {"status": "ok", "model_configured": bool(os.getenv("LLM_API_KEY"))}


@app.get("/api/report")
def report():
    return json.loads(Path("results.json").read_text())["summary"]


@app.get("/api/history")
def history():
    with db() as c:
        ids = c.execute(
            "SELECT id FROM orders WHERE user=? ORDER BY created DESC LIMIT 8",
            (uid.get(),),
        ).fetchall()
    return [track_order(row["id"]) for row in ids]


windows = defaultdict(deque)


def limited(scope):
    path = scope["path"]
    if path not in (
        "/api/login",
        "/api/signup",
        "/api/eval/token",
        "/api/chat",
        "/api/group",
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
        if scope["type"] == "http" and limited(scope):
            return await JSONResponse(
                {"detail": "Slow down and try again in a minute."}, 429
            )(scope, receive, send)
        if (
            scope["type"] != "http"
            or scope["path"].startswith("/assets/")
            or scope["path"]
            in (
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


app = Auth(app)
