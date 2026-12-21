import asyncio
import hashlib
import json
import secrets
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field

from agent import respond
from commerce import Profile, account, db, digest, mcp, nonce, track_order, uid

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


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
        raise HTTPException(400, str(e))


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
                                await queue.put({"tool": name})
                                r = await session.call_tool(name, args)
                                if r.isError:
                                    raise ValueError(
                                        r.content[0].text.split(": ", 1)[-1]
                                    )
                                return r.structuredContent

                            try:
                                reply = await respond(msg.text, call, state)
                            except ValueError as e:
                                reply = str(e)
                for word in reply.split(" "):
                    await queue.put({"text": word + " "})
                    await asyncio.sleep(0.009)
            except Exception:
                import logging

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
async def events():
    async def stream():
        last = None
        while True:
            try:
                o = track_order()
                if (o.order_id, o.status) != last:
                    last = o.order_id, o.status
                    yield "data: " + json.dumps(last) + "\n\n"
            except ValueError:
                pass
            yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")


app.mount("/", remote)


class Auth:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in (
            "/",
            "/api/signup",
            "/api/login",
            "/api/eval/token",
            "/docs",
            "/openapi.json",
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
                {"detail": "Bearer token required"},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
        reset = uid.set(row[0])
        scope.setdefault("state", {})["token"] = token
        try:
            await self.inner(scope, receive, send)
        finally:
            uid.reset(reset)


app = Auth(app)
