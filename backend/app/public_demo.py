"""Public demo: one private, temporary database per visitor. Off unless PUBLIC_DEMO=true.

There is no sign-in, so nothing a visitor writes may be seen by another. Each visitor gets a copy of a seeded
SQLite file, chosen by a random cookie, deleted when idle. Uploads stay in that copy, are small, and are
handled one at a time. Long jobs are refused.
"""
from __future__ import annotations

import asyncio
import re
import secrets
import shutil
import threading
import time
from collections import deque
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any

from anyio import to_thread
from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db.session import _make_engine, session_scope

COOKIE = "adinsight_demo"
_ID = re.compile(r"[0-9a-f]{32}")
MAX_BODY = 256 * 1024
DRAIN = 30 * 1024 * 1024
MAX_DB = 40 * 1024 * 1024
MAX_PER_MINUTE = 240
WORKERS = 3
WRITES = {"POST", "PUT", "PATCH", "DELETE"}
BLOCKED = [(re.compile(p), why) for p, why in [
    (r"^/api/kb/documents", "Changing the knowledge base is"),
    (r"^/api/eval/runs", "Running evaluations is"), (r"^/api/v2/benchmark/run/?$", "Running the benchmark is"),
    (r"^/api/llm/", "Testing the model connection is"), (r"^/api/v2/campaigns/\d+/schedule/?$", "Scheduled sync is")]]


UPLOAD = re.compile(r"^/api/(datasets/(preview|upload)|v2/mapping/(preview|import))/?$")
MAX_UPLOADS_PER_HOUR = 40


class Busy(Exception):
    pass


class _Box:
    def __init__(self, path: Path):
        self.path, self.active, self.used = path, 0, time.monotonic()
        self.hits: deque[float] = deque()
        self.uploads: deque[float] = deque()
        self.engine = _make_engine(f"sqlite:///{path}")
        self.make = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)


class Sandboxes:
    def __init__(self, s: Settings):
        self.template, self.limit, self.idle = s.demo_template_db, s.demo_max_visitors, s.demo_idle_minutes * 60
        self.dir = s.demo_sandbox_dir / "visitors"
        shutil.rmtree(self.dir, ignore_errors=True)       # leftovers of an earlier process
        self.dir.mkdir(parents=True, exist_ok=True)
        self.boxes: dict[str, _Box] = {}
        self.lock = threading.Lock()

    def _drop(self, sid: str) -> None:
        self.boxes.pop(sid).engine.dispose()
        for f in self.dir.glob(f"{sid}.db*"):
            f.unlink(missing_ok=True)

    def sweep(self) -> None:
        """Delete idle copies. Also called by health checks, so files go even when nobody visits."""
        with self.lock:
            self._sweep()

    def _sweep(self) -> None:
        now = time.monotonic()
        for k in [k for k, b in self.boxes.items() if not b.active and now - b.used > self.idle]:
            self._drop(k)

    def enter(self, sid: str) -> _Box:
        with self.lock:
            now = time.monotonic()
            self._sweep()
            if sid not in self.boxes:
                if len(self.boxes) >= self.limit:         # make room: the visitor who has been idle longest
                    free = [k for k, b in self.boxes.items() if not b.active]
                    if not free:
                        raise Busy
                    self._drop(min(free, key=lambda k: self.boxes[k].used))
                path = self.dir / f"{sid}.db"
                shutil.copyfile(self.template, path)
                self.boxes[sid] = _Box(path)
            b = self.boxes[sid]
            b.active += 1
            b.used = now
            return b

    def leave(self, b: _Box) -> None:
        with self.lock:
            b.active -= 1
            b.used = time.monotonic()

    def reset(self, sid: str) -> bool:
        with self.lock:
            b = self.boxes.get(sid)
            if b and b.active:
                return False
            if b:
                self._drop(sid)
            return True


HEADERS = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"), (b"x-robots-tag", b"noindex"),
           (b"content-security-policy", b"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")]


class SandboxMiddleware:
    """Plain ASGI, so the database choice also reaches worker threads and background tasks."""

    def __init__(self, app: Any, sandboxes: Sandboxes):
        self.app, self.sandboxes = app, sandboxes
        self.upload_gate = asyncio.Lock()

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Few worker threads: a free host has little memory, and waiting briefly beats being stopped by it.
        to_thread.current_default_thread_limiter().total_tokens = WORKERS
        head = {k: v.decode("latin-1") for k, v in scope["headers"]}
        path, method = scope["path"], scope["method"]
        is_page = not path.startswith(("/api/", "/assets/"))
        try:
            jar = SimpleCookie(head.get(b"cookie", ""))
            sid = jar[COOKIE].value if COOKIE in jar else ""
        except CookieError:
            sid = ""
        sid = sid if _ID.fullmatch(sid) else ""

        async def out(msg: dict) -> None:
            if msg["type"] == "http.response.start":
                msg["headers"] = [*msg.get("headers", []), *HEADERS]
                if is_page:
                    msg["headers"].append((b"cache-control", b"no-store"))
                    if not sid:                           # the page sets the cookie before any data request
                        secure = "; Secure" if head.get(b"x-forwarded-proto", scope.get("scheme")) == "https" else ""
                        msg["headers"].append((b"set-cookie", f"{COOKIE}={secrets.token_hex(16)}; Path=/; HttpOnly; SameSite=Lax{secure}".encode()))
            await send(msg)

        async def refuse(status: int, message: str) -> None:
            await JSONResponse({"detail": {"message": message}}, status)(scope, receive, out)

        if path == "/api/health":
            self.sandboxes.sweep()
        if not path.startswith("/api/") or path in ("/api/health", "/api/demo/status"):
            return await self.app(scope, receive, out)
        if not sid:
            return await refuse(403, "Open the page first and allow cookies: the demo needs one to keep your data separate.")
        is_upload = method == "POST" and UPLOAD.match(path) is not None
        if method in WRITES:
            for rx, what in BLOCKED:
                if rx.search(path):
                    return await refuse(403, f"{what} not available in the public demo. Run the app on your computer to use it.")
            # The stated length is enforced by the server. Bodies without one are refused, so nothing unbounded is read.
            size = head.get(b"content-length")
            limit = get_settings().upload_max_mb * 1024 * 1024 + 64 * 1024 if is_upload else MAX_BODY      # room for the form fields
            if (size is None and b"transfer-encoding" in head) or (size and (not size.isdigit() or int(size) > limit)):
                if size and size.isdigit() and int(size) <= DRAIN:      # answer after the upload, or browsers report a network error
                    more = True
                    while more:
                        msg = await receive()
                        more = msg["type"] == "http.request" and msg.get("more_body", False)
                return await refuse(413, f"File is larger than {get_settings().upload_max_mb} MB." if is_upload else "The request is too large for the public demo.")
        if path == "/api/demo/reset" and method == "POST":
            if not self.sandboxes.reset(sid):
                return await refuse(409, "Another action is still running. Try again in a moment.")
            return await JSONResponse({"reset": True})(scope, receive, out)
        try:
            box = self.sandboxes.enter(sid)
        except Busy:
            return await refuse(503, "The demo is busy. Try again in a minute.")
        token = None
        try:
            now = time.monotonic()
            while box.hits and now - box.hits[0] > 60:
                box.hits.popleft()
            if len(box.hits) >= MAX_PER_MINUTE:
                return await refuse(429, "Too many requests. Wait a minute and try again.")
            box.hits.append(now)
            if method in WRITES and sum(f.stat().st_size for f in box.path.parent.glob(f"{box.path.name}*")) > MAX_DB:
                return await refuse(409, "Your demo copy is full. Reset it to continue.")
            token = session_scope.set(box.make)
            if not is_upload:
                return await self.app(scope, receive, out)
            while box.uploads and now - box.uploads[0] > 3600:
                box.uploads.popleft()
            if len(box.uploads) >= MAX_UPLOADS_PER_HOUR:
                return await refuse(429, "Too many uploads. Try again in an hour.")
            box.uploads.append(now)
            body = await _receive_all(receive)            # read slow connections before taking the gate
            async with self.upload_gate:                  # one file in memory at a time
                await self.app(scope, body, out)
        finally:
            if token:
                session_scope.reset(token)
            self.sandboxes.leave(box)


async def _receive_all(receive: Any) -> Any:
    """The body is at most a few megabytes: its length was checked."""
    parts, more = [], True
    while more:
        msg = await receive()
        if msg["type"] == "http.disconnect":
            return receive
        parts.append(msg.get("body", b""))
        more = msg.get("more_body", False)
    sent = False

    async def replay() -> dict:
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": b"".join(parts), "more_body": False}

    return replay


router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/status")
def status(s: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {"public_demo": s.public_demo, "idle_minutes": s.demo_idle_minutes,
            "upload": {"max_mb": s.upload_max_mb, "max_rows": s.upload_max_rows, "excel": s.upload_excel}}


def serve_frontend(app: FastAPI, dist: Path) -> None:
    top = {f.name: f for f in dist.iterdir() if f.is_file()}      # a fixed list: a URL can never name another file
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Any:
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, 404)
        return FileResponse(top.get(path, top["index.html"]))
