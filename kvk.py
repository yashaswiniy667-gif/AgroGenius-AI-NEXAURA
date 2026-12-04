"""Krishi Vigyan Kendra (KVK) directory loader, matching, phone validation, and privacy-safe logging."""
import json
import math
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import DATA_DIR, KISAN_CALL_CENTRE

KVK_FILE = DATA_DIR / "kvk_directory.json"
KVK_LOG_DB = DATA_DIR / "kvk_logs.db"

# Explicit district spelling variants (no fuzzy guessing).
DISTRICT_ALIASES: Dict[str, str] = {
    "davangere": "davanagere",
    "davanagere": "davanagere",
    "bangalore": "bengaluru urban",
    "bengaluru": "bengaluru urban",
    "bangalore urban": "bengaluru urban",
    "bangalore rural": "bengaluru rural",
    "mysore": "mysuru",
    "belgaum": "belagavi",
    "bellary": "ballari",
    "bijapur": "vijayapura",
    "gulbarga": "kalaburagi",
    "shimoga": "shivamogga",
    "tumkur": "tumakuru",
    "chikmagalur": "chikkamagaluru",
    "chikkaballapur": "chikkaballapura",
    "chamrajnagar": "chamarajanagar",
    "hubli": "dharwad",
    "hubballi": "dharwad",
    "mangalore": "dakshina kannada",
    "mangaluru": "dakshina kannada",
    "karwar": "uttara kannada",
    "hassan": "hassan",
    "kodagu": "kodagu",
    "coorg": "kodagu",
}

_KVK_CACHE: Optional[List[Dict[str, Any]]] = None
_USER_MATCH_CACHE: Dict[Tuple[Any, str, str, str], Dict[str, Any]] = {}


def clear_kvk_cache() -> None:
    global _KVK_CACHE
    _KVK_CACHE = None
    _USER_MATCH_CACHE.clear()


def normalize_district(name: Optional[str]) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (name or "").strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    return DISTRICT_ALIASES.get(cleaned, cleaned)


def clean_phone(raw: Optional[str]) -> Optional[str]:
    """Extract digits only and validate basic Indian phone / toll-free format (8-12 digits)."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if not digits:
        return None
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        pass  # STD + landline (e.g. 08192230000)
    elif len(digits) == 11 and digits.startswith("1800"):
        pass  # Toll-free KCC
    elif 8 <= len(digits) <= 11:
        pass
    else:
        return None
    return digits


def format_tel_href(digits: Optional[str]) -> str:
    d = clean_phone(digits)
    if not d:
        return ""
    if len(d) == 10 and d[0] in ("6", "7", "8", "9"):
        return f"tel:+91{d}"
    return f"tel:{d}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def load_kvk_directory(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    global _KVK_CACHE
    target = Path(path) if path else KVK_FILE
    if path is None and _KVK_CACHE is not None:
        return _KVK_CACHE
    if not target.exists():
        rows: List[Dict[str, Any]] = []
    else:
        data = json.loads(target.read_text(encoding="utf-8"))
        rows = list(data.get("kvks", [])) if isinstance(data, dict) else list(data)
    if path is None:
        _KVK_CACHE = rows
    return rows


def _enrich_kvk(kvk: Dict[str, Any], distance_km: Optional[float] = None) -> Dict[str, Any]:
    out = dict(kvk)
    phones = [p for p in (clean_phone(x) for x in (out.get("phones") or [])) if p]
    out["phones"] = phones
    out["tel_links"] = [format_tel_href(p) for p in phones]
    out["distance_km"] = distance_km
    return out


def find_nearest_kvks(
    district: Optional[str] = None,
    state: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    kvks: Optional[List[Dict[str, Any]]] = None,
    limit: int = 3,
) -> Dict[str, Any]:
    """Resolve nearest KVKs in strict priority: district -> haversine distance -> state -> national fallback."""
    directory = kvks if kvks is not None else load_kvk_directory()
    norm_dist = normalize_district(district)
    norm_state = (state or "").strip().lower()

    def dist_for(row: Dict[str, Any]) -> Optional[float]:
        if lat is not None and lon is not None and row.get("latitude") is not None and row.get("longitude") is not None:
            return haversine_km(float(lat), float(lon), float(row["latitude"]), float(row["longitude"]))
        return None

    matched: List[Dict[str, Any]] = []
    method = "national_fallback"

    # 1. Exact normalized district match
    if norm_dist and directory:
        dist_hits = [r for r in directory if normalize_district(r.get("district")) == norm_dist]
        if dist_hits:
            method = "district"
            enriched = [_enrich_kvk(r, dist_for(r)) for r in dist_hits]
            enriched.sort(key=lambda r: (r["distance_km"] is None, r["distance_km"] or 0.0))
            matched = enriched[:limit]
            # Fill up to `limit` with nearest same-state alternatives if needed
            if len(matched) < limit:
                seen_ids = {m["id"] for m in matched}
                others = [
                    _enrich_kvk(r, dist_for(r))
                    for r in directory
                    if r.get("id") not in seen_ids and (not norm_state or (r.get("state") or "").strip().lower() == norm_state)
                ]
                others.sort(key=lambda r: (r["distance_km"] is None, r["distance_km"] or 0.0))
                matched.extend(others[: max(0, limit - len(matched))])

    # 2. Nearest by haversine distance if coordinates exist
    if not matched and lat is not None and lon is not None and directory:
        with_coords = []
        for r in directory:
            d_km = dist_for(r)
            if d_km is not None:
                with_coords.append(_enrich_kvk(r, d_km))
        if with_coords:
            method = "distance"
            with_coords.sort(key=lambda r: r["distance_km"])
            matched = with_coords[:limit]

    # 3. Same state fallback
    if not matched and norm_state and directory:
        state_hits = [_enrich_kvk(r, dist_for(r)) for r in directory if (r.get("state") or "").strip().lower() == norm_state]
        if state_hits:
            method = "state"
            matched = state_hits[:limit]

    # 4. National fallback (Kisan Call Centre)
    kcc = _enrich_kvk(KISAN_CALL_CENTRE, None)
    if not matched:
        method = "national_fallback"
        return {
            "match_method": method,
            "primary": kcc,
            "alternatives": [],
            "kvks": [kcc],
            "distance_km": None,
            "national_fallback": kcc,
        }

    return {
        "match_method": method,
        "primary": matched[0],
        "alternatives": matched[1:limit],
        "kvks": matched[:limit],
        "distance_km": matched[0].get("distance_km"),
        "national_fallback": kcc,
    }


def cached_find_nearest_kvks(
    user_id: Any,
    field_id: str = "",
    district: Optional[str] = None,
    state: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> Dict[str, Any]:
    key = (user_id, field_id or "", normalize_district(district), (state or "").strip().lower())
    if key in _USER_MATCH_CACHE:
        return _USER_MATCH_CACHE[key]
    res = find_nearest_kvks(district=district, state=state, lat=lat, lon=lon)
    _USER_MATCH_CACHE[key] = res
    return res


def log_kvk_action(kvk_id: str, action: str, db_path: Optional[Path] = None) -> None:
    """Privacy-safe usage log: stores only kvk_id, action type, and UTC timestamp."""
    allowed = {"call", "directions", "website", "email", "share_whatsapp", "share_copy", "share_email"}
    act = action if action in allowed else "other"
    target = Path(db_path) if db_path else KVK_LOG_DB
    target.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(target)
    try:
        with c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS kvk_action_logs ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, kvk_id TEXT NOT NULL, action TEXT NOT NULL, created_at REAL NOT NULL)"
            )
            c.execute("INSERT INTO kvk_action_logs (kvk_id, action, created_at) VALUES (?, ?, ?)", (kvk_id[:80], act, time.time()))
    finally:
        c.close()
