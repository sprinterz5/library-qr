"""Admin login with a signed cookie instead of ?pin= in every URL.

The PIN (ADMIN_PIN in .env) is typed once on /admin/login; the browser then
keeps an HMAC-signed `admin_session` cookie for 30 days. One middleware
guards every admin-only path, so routes don't check the PIN themselves.
Old bookmarks with ?pin=<correct> still work: they set the cookie and
redirect to the same page without the PIN in the address bar.
"""
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.core.config import ADMIN_PIN, DB_PATH

COOKIE = "admin_session"
MAX_AGE = 30 * 24 * 3600

SCAN_COOKIE = "scan_session"
SCAN_MAX_AGE = 12 * 3600


def _load_secret() -> str:
    """Random signing key, kept next to the database so restarts don't log anyone out."""
    path = Path(DB_PATH).parent / ".session_secret"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        secret = path.read_text().strip()
        if not secret:
            raise RuntimeError(f"{path} is empty: delete it and restart")
        return secret
    secret = secrets.token_hex(32)
    with os.fdopen(fd, "w") as f:
        f.write(secret)
    return secret


# Never derived from the PIN alone: whoever knows or guesses a short PIN could
# forge cookies offline. Changing ADMIN_PIN still logs every admin out.
_SECRET = f"{os.getenv('ADMIN_SESSION_SECRET') or _load_secret()}:{ADMIN_PIN}".encode()

# Paths only the librarian may use.
_PROTECTED_PREFIXES = ("/admin", "/rpa/", "/diag/")
_PROTECTED_EXACT = ("/api/readers/search",)
_OPEN = ("/admin/login", "/admin/logout")

# Used by the scan page. They need the cookie that /scan sets, so whoever can't
# open /scan (nginx limits it to the campus network) can't call these directly.
_SCAN_ONLY = ("/submit", "/api/readers/search-by-cardcode")

_FAIL_LIMIT = 10
_FAIL_WINDOW = 15 * 60
_failures: dict[str, list[float]] = {}


def _sign(purpose: str, expires: int) -> str:
    sig = hmac.new(_SECRET, f"{purpose}:{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def _valid(request: Request, cookie: str) -> bool:
    token = request.cookies.get(cookie, "")
    expires, _, _sig = token.partition(".")
    if not (expires.isascii() and expires.isdigit()) or int(expires) < time.time():
        return False
    return hmac.compare_digest(token.encode(), _sign(cookie, int(expires)).encode())


def is_admin(request: Request) -> bool:
    return _valid(request, COOKIE)


def pin_ok(pin: str) -> bool:
    return bool(pin) and hmac.compare_digest(pin.encode(), ADMIN_PIN.encode())


def _set_cookie(response, request: Request, name: str, max_age: int) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(name, _sign(name, int(time.time()) + max_age), max_age=max_age,
                        httponly=True, samesite="lax", secure=secure, path="/")


def set_session(response, request: Request) -> None:
    _set_cookie(response, request, COOKIE, MAX_AGE)


def set_scan_session(response, request: Request) -> None:
    _set_cookie(response, request, SCAN_COOKIE, SCAN_MAX_AGE)


def client_ip(request: Request) -> str:
    # nginx overwrites X-Real-IP; X-Forwarded-For starts with whatever the client sent.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def too_many_failures(ip: str) -> bool:
    now = time.time()
    recent = [t for t in _failures.get(ip, []) if now - t < _FAIL_WINDOW]
    _failures[ip] = recent
    return len(recent) >= _FAIL_LIMIT


def record_failure(ip: str) -> None:
    _failures.setdefault(ip, []).append(time.time())


def _protected(path: str) -> bool:
    if path in _OPEN:
        return False
    return path in _PROTECTED_EXACT or path == "/admin" or path.startswith(_PROTECTED_PREFIXES)


async def admin_guard(request: Request, call_next):
    path = request.url.path
    if path in _SCAN_ONLY and not (_valid(request, SCAN_COOKIE) or is_admin(request)):
        if path == "/submit":
            return RedirectResponse("/scan?expired=1", status_code=303)
        return JSONResponse({"ok": False, "error": "Open the scan page first", "expired": True}, status_code=403)
    if not _protected(path):
        return await call_next(request)

    legacy_pin = request.query_params.get("pin")
    if request.method == "GET" and legacy_pin is not None:
        ip = client_ip(request)
        if not too_many_failures(ip) and pin_ok(legacy_pin):
            query = [(k, v) for k, v in request.query_params.multi_items() if k != "pin"]
            target = path if path != "/admin" else "/admin/returns"
            response = RedirectResponse(target + (f"?{urlencode(query)}" if query else ""), status_code=303)
            set_session(response, request)
            return response
        record_failure(ip)

    if is_admin(request):
        return await call_next(request)

    if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
        nxt = path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/admin/login?" + urlencode({"next": nxt}), status_code=303)
    return JSONResponse({"ok": False, "error": "Admin login required"}, status_code=403)
