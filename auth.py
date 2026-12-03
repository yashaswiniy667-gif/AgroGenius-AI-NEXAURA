"""AgroGenius AI - minimal account system (standard library only).

SQLite user table, PBKDF2-SHA256 password hashes, HMAC-signed HttpOnly session cookie.
Set AGRO_SECRET in the environment for production; otherwise a random key is stored in data/.secret.
"""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .config import DATA_DIR

COOKIE, TTL, ITER = "agro_session", 7 * 86400, 200_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
router = APIRouter(prefix="/api/auth", tags=["auth"])
_fails: dict = {}  # email -> (count, window_start)


def _secret() -> bytes:
    env = os.environ.get("AGRO_SECRET")
    if env:
        return env.encode()
    DATA_DIR.mkdir(exist_ok=True)
    p = DATA_DIR / ".secret"
    if not p.exists():
        p.write_text(secrets.token_hex(32))
    return p.read_text().strip().encode()


def _db():
    DATA_DIR.mkdir(exist_ok=True)
    c = sqlite3.connect(DATA_DIR / "users.db")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
              "email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, pw TEXT NOT NULL, created REAL NOT NULL)")
    return c


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITER).hex()


def _sign(uid: int) -> str:
    body = f"{uid}.{int(time.time()) + TTL}"
    return body + "." + hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()


def current_user(request: Request):
    """Return {id,name,email} for a valid session cookie, else None."""
    tok = request.cookies.get(COOKIE, "")
    try:
        uid, exp, sig = tok.split(".")
        good = hmac.new(_secret(), f"{uid}.{exp}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good) or int(exp) < time.time():
            return None
        with _db() as c:
            r = c.execute("SELECT id,name,email FROM users WHERE id=?", (int(uid),)).fetchone()
        return dict(r) if r else None
    except Exception:
        return None


def _set_cookie(request: Request, resp: Response, uid: int):
    resp.set_cookie(COOKIE, _sign(uid), max_age=TTL, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https", path="/")


class RegisterIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    email: str = Field(..., max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(..., max_length=120)
    password: str = Field(..., max_length=128)


def _err(status, msg, code):
    return HTTPException(status, detail=dict(message=msg, code=code))


@router.post("/register")
def register(inp: RegisterIn, request: Request, response: Response):
    email = inp.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise _err(400, "Enter a valid email address.", "bad_email")
    salt = secrets.token_bytes(16)
    try:
        with _db() as c:
            cur = c.execute("INSERT INTO users(name,email,salt,pw,created) VALUES(?,?,?,?,?)",
                            (inp.name.strip(), email, salt.hex(), _hash(inp.password, salt), time.time()))
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        raise _err(409, "An account with this email already exists. Please sign in.", "exists")
    _set_cookie(request, response, uid)
    return dict(name=inp.name.strip(), email=email)


@router.post("/login")
def login(inp: LoginIn, request: Request, response: Response):
    email = inp.email.strip().lower()
    n, t0 = _fails.get(email, (0, time.time()))
    if time.time() - t0 > 600:
        n, t0 = 0, time.time()
    if n >= 5:
        raise _err(429, "Too many attempts. Please wait a few minutes and try again.", "rate_limited")
    with _db() as c:
        r = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    salt = bytes.fromhex(r["salt"]) if r else b"\0" * 16  # same work either way: no user enumeration by timing
    ok = hmac.compare_digest(_hash(inp.password, salt), r["pw"] if r else "x" * 64) and r is not None
    if not ok:
        _fails[email] = (n + 1, t0)
        raise _err(401, "Email or password is incorrect.", "bad_credentials")
    _fails.pop(email, None)
    _set_cookie(request, response, r["id"])
    return dict(name=r["name"], email=r["email"])


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return dict(ok=True)


@router.get("/me")
def me(request: Request):
    u = current_user(request)
    if not u:
        raise _err(401, "Not signed in.", "unauthenticated")
    return dict(name=u["name"], email=u["email"])
