"""Farmer Marketplace: sell / buy listings + private inquiries.

Privacy by design: phone numbers are never shown publicly. A buyer sends an inquiry (name, phone, message);
only the listing owner (secret token) can read inquiries and call back. Listings expire after 30 days.
Demo listings are clearly flagged. For a public deployment add login, moderation and rate limiting.
"""
import hashlib
import hmac
import json
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone

from . import models
from .config import CROPS, DATA_DIR
from .soil.reference import DISTRICTS

_LOCK = threading.Lock()
PHONE_RX = re.compile(r"^(?:\+91[\s-]?)?[6-9]\d{9}$")
LIFETIME_DAYS = 30
MAX_LISTINGS, MAX_INQ = 3000, 30


def _path():
    p = DATA_DIR / "marketplace"
    p.mkdir(parents=True, exist_ok=True)
    return p / "listings.json"


def _now():
    return datetime.now(timezone.utc)


def _clean(s, n):
    return "".join(ch for ch in str(s or "") if ch.isprintable()).strip()[:n]


def _hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


def _load():
    p = _path()
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def _save(items):
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items), "utf-8")
    tmp.replace(p)


def _seed():
    now = _now()
    demo = [("sell", "tomato", 40, 1500, "Kolar", "Fresh graded tomatoes, crates available", "Demo farmer A"),
            ("sell", "maize", 120, 2100, "Davanagere", "Dry maize, moisture below 14%", "Demo farmer B"),
            ("sell", "ragi", 60, 4300, "Tumakuru", "Clean ragi, ready for pickup", "Demo farmer C"),
            ("buy", "groundnut", 200, 6200, "Chitradurga", "Mill looking for pods, weekly supply", "Demo buyer D"),
            ("buy", "onion", 150, 1800, "Bengaluru Urban", "Wholesale buyer for graded onions", "Demo buyer E"),
            ("sell", "tur", 35, 7400, "Kalaburagi", "New season tur dal grade", "Demo farmer F")]
    items = []
    for kind, crop, q, p, d, note, nm in demo:
        items.append(dict(id=uuid.uuid4().hex[:12], kind=kind, crop=crop, quantity_q=q, price_per_q=p, district=d, village="", notes=note,
                          display_name=nm, token_hash=None, created=now.isoformat(timespec="seconds"),
                          expires=(now + timedelta(days=LIFETIME_DAYS)).isoformat(timespec="seconds"), demo=True, inquiries=[]))
    return items


def _items():
    items = _load()
    if items is None:
        items = _seed()
        _save(items)
    now = _now().isoformat(timespec="seconds")
    return [i for i in items if i["expires"] > now]


def _ref_price(crop):
    try:
        return round(models.price_forecast(crop)["hist"][-1])
    except Exception:
        return None


def _public(it):
    ref = _ref_price(it["crop"])
    d = {k: it[k] for k in ("id", "kind", "crop", "quantity_q", "price_per_q", "district", "village", "notes", "display_name", "created", "expires", "demo")}
    d["crop_name"] = CROPS[it["crop"]]["name"]
    d["ref_price"] = ref
    d["vs_ref_pct"] = round((it["price_per_q"] / ref - 1) * 100, 1) if ref else None
    d["inquiry_count"] = len(it["inquiries"])
    return d


def list_listings(kind=None, crop=None, district=None):
    with _LOCK:
        items = _items()
    out = [i for i in items if (not kind or i["kind"] == kind) and (not crop or i["crop"] == crop) and (not district or i["district"] == district)]
    out.sort(key=lambda i: i["created"], reverse=True)
    return [_public(i) for i in out]


def create(data):
    kind = data.get("kind")
    if kind not in ("sell", "buy"):
        raise ValueError("Choose whether you want to sell or buy.")
    crop = data.get("crop")
    if crop not in CROPS:
        raise ValueError("Choose a crop.")
    if data.get("district") not in DISTRICTS:
        raise ValueError("Choose a district.")
    try:
        q, p = float(data.get("quantity_q")), float(data.get("price_per_q"))
    except (TypeError, ValueError):
        raise ValueError("Quantity and price must be numbers.")
    if not 0.1 <= q <= 100000:
        raise ValueError("Quantity must be between 0.1 and 100000 quintals.")
    if not 1 <= p <= 200000:
        raise ValueError("Price must be between Rs 1 and Rs 200000 per quintal.")
    name = _clean(data.get("display_name"), 60)
    if len(name) < 2:
        raise ValueError("Please enter your name (it is shown on the listing).")
    token = secrets.token_urlsafe(18)
    now = _now()
    it = dict(id=uuid.uuid4().hex[:12], kind=kind, crop=crop, quantity_q=round(q, 2), price_per_q=round(p, 2), district=data["district"],
              village=_clean(data.get("village"), 60), notes=_clean(data.get("notes"), 300), display_name=name, token_hash=_hash(token),
              created=now.isoformat(), expires=(now + timedelta(days=LIFETIME_DAYS)).isoformat(timespec="seconds"), demo=False, inquiries=[])
    with _LOCK:
        items = _items()
        if len(items) >= MAX_LISTINGS:
            raise ValueError("The marketplace is full right now. Please try again later.")
        items.append(it)
        _save(items)
    return dict(listing=_public(it), owner_token=token)


def _find(items, lid):
    for i in items:
        if i["id"] == lid:
            return i
    raise KeyError("Listing not found or expired.")


def inquire(lid, data):
    name, msg = _clean(data.get("name"), 60), _clean(data.get("message"), 300)
    phone = re.sub(r"\s", "", str(data.get("phone") or ""))
    if len(name) < 2:
        raise ValueError("Please enter your name.")
    if not PHONE_RX.match(phone):
        raise ValueError("Please enter a valid 10-digit Indian mobile number.")
    with _LOCK:
        items = _items()
        it = _find(items, lid)
        if len(it["inquiries"]) >= MAX_INQ:
            raise ValueError("This listing has reached its inquiry limit.")
        if any(x["phone"] == phone for x in it["inquiries"]):
            raise ValueError("You have already sent an inquiry for this listing.")
        it["inquiries"].append(dict(id=uuid.uuid4().hex[:8], name=name, phone=phone, message=msg, created=_now().isoformat(timespec="seconds")))
        _save(items)
    return dict(sent=True, note="The owner can now see your name and number and may call you. Never pay in advance to someone you have not met.")


def _owner(items, lid, token):
    it = _find(items, lid)
    if it.get("demo") or not it["token_hash"] or not token or not hmac.compare_digest(it["token_hash"], _hash(token)):
        raise PermissionError("Access denied.")
    return it


def inquiries(lid, token):
    with _LOCK:
        return dict(inquiries=_owner(_items(), lid, token)["inquiries"])


def delete(lid, token):
    with _LOCK:
        items = _items()
        it = _owner(items, lid, token)
        items.remove(it)
        _save(items)
    return dict(deleted=True)
