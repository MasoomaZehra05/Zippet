"""The safety checks that every request goes through."""

import json
import re
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

MAX_BODY_BYTES = 200_000
MAX_CHATS_PER_MINUTE = 15
MAX_CHATS_AT_ONCE = 1
MAX_VISITORS_TRACKED = 5_000

SECURITY_HEADERS = {
    # Only our own files may run, so injected scripts are blocked.
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    # Stops other websites from placing this page inside theirs.
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    # Asks the browser not to keep a copy of the page or the answers.
    "cache-control": "no-store",
}

# Invisible characters that can hide instructions inside pasted text.
HIDDEN_CHARACTERS = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u2060\ufeff\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]"
)


# Removes invisible characters and extra space around the text.
def clean_text(text: str) -> str:
    return HIDDEN_CHARACTERS.sub("", text.replace("\r\n", "\n")).strip()


# Checks that a request came from our own page and not from another website.
def is_same_site(headers) -> bool:
    if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = headers.get("origin")
    return origin is None or urlsplit(origin).netloc == headers.get("host")


# Sends a short error without going through the rest of the app.
async def send_error(send, status: int, message: str):
    body = json.dumps({"detail": message}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


# Adds the security headers to every response, including errors.
class SecurityHeaders:
    # Keeps the app that comes next.
    def __init__(self, app):
        self.app = app

    # Passes the request on and adds the headers on the way back.
    async def __call__(self, scope, receive, send):
        # Slips our headers in just before the response leaves.
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                ours = [(name.encode(), value.encode()) for name, value in SECURITY_HEADERS.items()]
                names = {name for name, _ in ours}
                kept = [pair for pair in message.get("headers", []) if pair[0].lower() not in names]
                message = {**message, "headers": kept + ours}
            await send(message)

        await self.app(scope, receive, send_with_headers if scope["type"] == "http" else send)


# Refuses requests that are too big before they fill up the memory.
class BodyLimit:
    # Keeps the app that comes next.
    def __init__(self, app):
        self.app = app

    # Reads the request in parts and stops as soon as it gets too big.
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, send)
        body = b""
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY_BYTES:
                return await send_error(send, 413, "That message is too big.")
        waiting = [{"type": "http.request", "body": body, "more_body": False}]

        # Gives the app the text we already read, then listens as normal.
        async def replay():
            return waiting.pop() if waiting else await receive()

        await self.app(scope, replay, send)


# Limits how many questions one visitor can ask per minute.
class RateLimiter:
    # Starts with an empty list of visitors, kept in memory only.
    def __init__(self, limit: int = MAX_CHATS_PER_MINUTE, seconds: int = 60):
        self.limit = limit
        self.seconds = seconds
        self.visits = defaultdict(deque)
        self.lock = threading.Lock()

    # Forgets visitors who have not asked anything recently.
    def forget_old(self, now: float):
        for visitor in list(self.visits):
            if now - self.visits[visitor][-1] >= self.seconds:
                del self.visits[visitor]

    # Says yes if the visitor may ask another question now.
    def allow(self, visitor: str) -> bool:
        now = time.monotonic()
        with self.lock:
            if visitor not in self.visits and len(self.visits) >= MAX_VISITORS_TRACKED:
                self.forget_old(now)
                if len(self.visits) >= MAX_VISITORS_TRACKED:
                    return False
            times = self.visits[visitor]
            while times and now - times[0] >= self.seconds:
                times.popleft()
            if len(times) >= self.limit:
                return False
            times.append(now)
            return True


# Makes sure only a few answers are written at once, so the laptop stays usable.
class ChatSlots:
    # Sets how many answers may run together.
    def __init__(self, count: int = MAX_CHATS_AT_ONCE):
        self.slots = threading.BoundedSemaphore(count)

    # Waits a few seconds for a free place.
    def take(self, wait: float = 5) -> bool:
        return self.slots.acquire(timeout=wait)

    # Frees the place for the next question.
    def give_back(self):
        self.slots.release()
