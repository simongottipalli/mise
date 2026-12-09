#!/usr/bin/env python3
"""Mise family API: lets family members use the cookbook without a GitHub account.

The website's forms send requests here. After checking the family password,
this service opens a GitHub issue in the cookbook repo, using your GitHub
token. The cookbook's existing GitHub Actions then do the actual work
(importing a recipe, logging a cook, updating the wishlist), exactly as if
you had opened the issue yourself.

Standard library only. Configure with environment variables:

    GITHUB_TOKEN      Fine-grained token: this repo only, "Issues: Read and write".
    GITHUB_REPO       e.g. simongottipalli/mise
    FAMILY_PASSWORD   The shared family password. Changing it signs everyone out.
    ALLOWED_ORIGIN    The website's origin, e.g. https://simongottipalli.github.io
    PORT              Port to listen on (default 8080).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GITHUB_API = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "")
FAMILY_PASSWORD = os.environ.get("FAMILY_PASSWORD", "")
ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGIN", "").split(",") if o.strip()}
PORT = int(os.environ.get("PORT", "8080"))

SESSION_DAYS = 365
URL_RE = re.compile(r"^https?://[^\s<>\"]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
MULTILINE = {"notes", "description", "ingredients", "instructions"}


# --------------------------------------------------------------------------
# Sessions: a signed "name + time" token, kept in the browser.
# The signing key comes from the password, so a new password signs everyone out.
# --------------------------------------------------------------------------

def _key() -> bytes:
    return hashlib.sha256(("mise-family:" + FAMILY_PASSWORD).encode()).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def make_token(name: str) -> str:
    payload = _b64(json.dumps({"n": name, "t": int(time.time())}).encode())
    signature = _b64(hmac.new(_key(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def read_token(token: str) -> str | None:
    """Return the family member's name, or None if the token isn't valid."""
    try:
        payload, signature = token.split(".")
        expected = _b64(hmac.new(_key(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if time.time() - data["t"] > SESSION_DAYS * 86400:
            return None
        return str(data["n"])[:40]
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


# --------------------------------------------------------------------------
# Rate limits (in memory; reset when the service restarts)
# --------------------------------------------------------------------------

class RateLimit:
    def __init__(self, limit: int, seconds: int):
        self.limit, self.seconds = limit, seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self.lock:
            hits = self.hits[key]
            while hits and now - hits[0] > self.seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


LOGIN_LIMIT = RateLimit(8, 15 * 60)      # wrong-password guesses per IP
SUBMIT_LIMIT = RateLimit(40, 60 * 60)    # changes per person per hour
STATUS_LIMIT = RateLimit(400, 60 * 60)   # progress checks per person per hour


# --------------------------------------------------------------------------
# Turning a form into an issue the cookbook's workflows understand
# --------------------------------------------------------------------------

class BadRequest(Exception):
    pass


def text(data: dict, key: str, max_len: int, required: bool = False) -> str:
    value = data.get(key)
    if value is None:
        value = ""
    elif key in MULTILINE:
        # Lines starting with "#" would break the issue's "### Heading" sections.
        value = "\n".join(re.sub(r"^#+\s*", "", line.rstrip()) for line in str(value).strip().splitlines())
    else:
        value = " ".join(str(value).split())
    if required and not value:
        raise BadRequest(f"Please fill in {key}.")
    if len(value) > max_len:
        raise BadRequest(f"{key} is too long.")
    return value


def section(label: str, value: str) -> str:
    return f"### {label}\n\n{value or '_No response_'}"


def build_issue(kind: str, data: dict, who: str) -> tuple[str, str]:
    by = section("Added by", who)
    if kind == "add":
        link = text(data, "link", 2000, required=True)
        if not URL_RE.match(link):
            raise BadRequest("That doesn't look like a web address. It should start with https://")
        wish = text(data, "wish", 90)
        if wish and not SLUG_RE.match(wish):
            raise BadRequest("Unknown wishlist dish.")
        dish = text(data, "dish", 120)
        title = f"Add recipe: {dish}" if dish else "Add recipe"
        return title, "\n\n".join([section("Recipe link", link), section("Wishlist dish", wish), by])
    if kind == "made":
        recipe = text(data, "recipe", 90, required=True)
        if not SLUG_RE.match(recipe):
            raise BadRequest("Unknown recipe.")
        date = text(data, "date", 10)
        if date and not DATE_RE.match(date):
            raise BadRequest("Use a date like 2026-12-03.")
        approved = "X" if data.get("approved") else " "
        title = f"Made: {text(data, 'title', 120) or recipe}"
        return title, "\n\n".join([
            section("Recipe", recipe),
            section("When did you make it?", date),
            section("Verdict", f"- [{approved}] Tried & approved, give it the green seal"),
            by,
        ])
    if kind == "wish":
        dish = text(data, "dish", 120, required=True)
        link = text(data, "link", 2000)
        if link and not URL_RE.match(link):
            raise BadRequest("The inspiration link should start with https://")
        notes = text(data, "notes", 2000)
        return f"Wish: {dish}", "\n\n".join([
            section("Dish", dish), section("Notes", notes), section("Inspiration link", link), by])
    if kind == "write":
        recipe = text(data, "recipe", 90)
        if recipe and not SLUG_RE.match(recipe):
            raise BadRequest("Unknown recipe.")
        name = text(data, "title", 120, required=True)
        status = "Finished" if data.get("finished") else "Draft"
        return f"Write recipe: {name}", "\n\n".join([
            section("Recipe", recipe),
            section("Title", name),
            section("Servings", text(data, "servings", 60)),
            section("Total time", text(data, "time", 60)),
            section("Tags", text(data, "tags", 200)),
            section("Description", text(data, "description", 2000)),
            section("Ingredients", text(data, "ingredients", 8000)),
            section("Instructions", text(data, "instructions", 15000)),
            section("Notes", text(data, "notes", 4000)),
            section("Status", status),
            by,
        ])
    if kind == "unwish":
        wish = text(data, "wish", 90, required=True)
        if not SLUG_RE.match(wish):
            raise BadRequest("Unknown wishlist dish.")
        dish = text(data, "dish", 120) or wish
        return f"Remove wish: {dish}", "\n\n".join([section("Wishlist dish", wish), by])
    raise BadRequest("Unknown action.")


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------

def github(method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(
        f"{GITHUB_API}/repos/{GITHUB_REPO}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "mise-family-api",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read() or b"null")


def issue_status(number: int) -> dict:
    issue = github("GET", f"/issues/{number}")
    comments = github("GET", f"/issues/{number}/comments?per_page=20") if issue.get("comments") else []
    last = comments[-1]["body"] if comments else ""
    return {
        "state": issue.get("state"),
        "message": last,
        "ok": issue.get("state") == "closed" and not last.startswith("⚠️"),
        "failed": last.startswith("⚠️"),
    }


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "MiseFamily/1.0"

    def log_message(self, fmt, *args):  # keep logs short and free of secrets
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    # -- helpers --
    def client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "")
        return forwarded.split(",")[0].strip() or self.client_address[0]

    def cors(self) -> None:
        origin = (self.headers.get("Origin") or "").rstrip("/")
        if origin and origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Max-Age", "86400")

    def reply(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 60_000:
            raise BadRequest("Request too large.")
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as err:
            raise BadRequest("Invalid request.") from err
        if not isinstance(data, dict):
            raise BadRequest("Invalid request.")
        return data

    def member(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        return read_token(auth[7:]) if auth.startswith("Bearer ") else None

    # -- routes --
    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/health"):
            return self.reply(200, {"ok": True, "service": "mise-family-api"})
        match = re.fullmatch(r"/api/issues/(\d{1,7})", path)
        if match:
            who = self.member()
            if not who:
                return self.reply(401, {"error": "Please sign in again."})
            if not STATUS_LIMIT.allow(who):
                return self.reply(429, {"error": "Too many checks, try again later."})
            try:
                return self.reply(200, issue_status(int(match.group(1))))
            except urllib.error.HTTPError as err:
                return self.reply(502, {"error": f"GitHub answered {err.code}."})
            except urllib.error.URLError:
                return self.reply(502, {"error": "Couldn't reach GitHub."})
        if path == "/api/me":
            who = self.member()
            return self.reply(200 if who else 401, {"name": who} if who else {"error": "Not signed in."})
        self.reply(404, {"error": "Not found."})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            data = self.read_json()
            if path == "/api/login":
                return self.login(data)
            if path == "/api/submit":
                return self.submit(data)
        except BadRequest as err:
            return self.reply(400, {"error": str(err)})
        self.reply(404, {"error": "Not found."})

    def login(self, data: dict):
        ip = self.client_ip()
        name = text(data, "name", 40, required=True)
        password = str(data.get("password") or "")
        if not FAMILY_PASSWORD:
            return self.reply(503, {"error": "The family password hasn't been set up yet."})
        if not hmac.compare_digest(password.encode(), FAMILY_PASSWORD.encode()):
            if not LOGIN_LIMIT.allow(ip):
                return self.reply(429, {"error": "Too many attempts. Try again in 15 minutes."})
            return self.reply(403, {"error": "That's not the family password."})
        return self.reply(200, {"token": make_token(name), "name": name})

    def submit(self, data: dict):
        who = self.member()
        if not who:
            return self.reply(401, {"error": "Please sign in again."})
        if not SUBMIT_LIMIT.allow(who):
            return self.reply(429, {"error": "That's a lot of changes! Try again in a while."})
        title, body = build_issue(str(data.get("kind")), data, who)
        try:
            issue = github("POST", "/issues", {"title": title, "body": body})
        except urllib.error.HTTPError as err:
            return self.reply(502, {"error": f"GitHub answered {err.code}. Check the service's token."})
        except urllib.error.URLError:
            return self.reply(502, {"error": "Couldn't reach GitHub."})
        return self.reply(200, {"issue": issue["number"]})


def main() -> None:
    missing = [k for k, v in (("GITHUB_TOKEN", GITHUB_TOKEN), ("GITHUB_REPO", GITHUB_REPO),
                              ("FAMILY_PASSWORD", FAMILY_PASSWORD), ("ALLOWED_ORIGIN", ALLOWED_ORIGINS)) if not v]
    if missing:
        print(f"Warning: missing settings: {', '.join(missing)}", file=sys.stderr)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Mise family API listening on port {PORT}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
