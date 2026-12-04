"""FastAPI routes for Satellite-Based Neighbourhood Crop Disease Early Warning System."""
import json
import logging
import math
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..auth import current_user
from ..config import CITIES, CROPS, DATA_DIR
from . import analysis as zone_analysis, scheduler, sentinel_provider
from .db import SatelliteDB, centroid_of_polygon, get_db, polygon_area_acres
from .imagery import integration_status, retrieve_observations
from .notifications import dispatch_neighbourhood_alerts, dispatch_own_field_alert
from .risk import analyze_farm_stress, estimate_growth_stage, neighbourhood_summary

log = logging.getLogger("agrogenius.satellite.api")
router = APIRouter(prefix="/api/satellite", tags=["satellite"])

_rate_window: Dict[str, List[float]] = {}
_INDEX_CACHE: Optional[Dict[str, Any]] = None
_DISTRICT_CACHE: Dict[str, Dict[str, List[str]]] = {}
_GEOCODE_CACHE: Dict[str, Dict[str, Any]] = {}
_NOMINATIM_LOCK = threading.Lock()
_LAST_NOMINATIM_TS = 0.0

_DIST_ALIAS = {
    "Davangere": "Davanagere",
    "Bagalkot": "Bagalkote",
    "Mysore": "Mysuru",
    "Bangalore Rural": "Bengaluru Rural",
    "Bangalore Urban": "Bengaluru Urban",
    "Ramanagara": "Bengaluru South",
}


def _load_index() -> Dict[str, Dict[str, Any]]:
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        p = DATA_DIR / "locations" / "index.json"
        if p.exists():
            _INDEX_CACHE = json.loads(p.read_text(encoding="utf-8")).get("districts", {})
        else:
            _INDEX_CACHE = {}
    return _INDEX_CACHE


def _load_district_villages(district: str) -> Dict[str, List[str]]:
    if district in _DISTRICT_CACHE:
        return _DISTRICT_CACHE[district]
    idx = _load_index()
    info = idx.get(district)
    if not info:
        return {}
    p = DATA_DIR / "locations" / f"{info['slug']}.json"
    if not p.exists():
        return {}
    talukas = json.loads(p.read_text(encoding="utf-8")).get("talukas", {})
    _DISTRICT_CACHE[district] = talukas
    return talukas


def _norm_district(district: str) -> str:
    d = (district or "").strip()
    return _DIST_ALIAS.get(d, d)


def _require_user(request: Request) -> Dict[str, Any]:
    u = current_user(request)
    if not u:
        raise HTTPException(401, detail=dict(message="Please sign in to access Satellite Early Warning.", code="unauthorized"))
    return u


def _rate_limit(key: str, max_calls: int = 20, window_s: int = 60):
    now = time.time()
    hits = [t for t in _rate_window.get(key, []) if now - t < window_s]
    if len(hits) >= max_calls:
        raise HTTPException(429, detail=dict(message="Too many requests. Please wait a moment.", code="rate_limited"))
    hits.append(now)
    _rate_window[key] = hits


class FarmCreateIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    farmer_name: Optional[str] = Field(None, max_length=80)
    crop: str
    sowing_date: str = Field(..., min_length=10, max_length=10)
    district: str = "Davanagere"
    taluka: Optional[str] = Field(None, max_length=80)
    village: Optional[str] = Field(None, max_length=120)
    area_acres: Optional[float] = Field(None, gt=0, le=2000)
    centroid_lat: Optional[float] = Field(None, ge=-90, le=90)
    centroid_lon: Optional[float] = Field(None, ge=-180, le=180)
    boundary_geojson: Optional[Dict[str, Any]] = None


class AnalyzeIn(BaseModel):
    confirmed_disease: Optional[str] = Field(None, max_length=120)
    inject_demo_stress: Optional[float] = Field(None, ge=0.0, le=0.6)


class PrefsIn(BaseModel):
    radius_m: int = Field(3000, ge=500, le=5000)
    min_risk_level: str = "Watch"
    in_app_enabled: bool = True
    push_enabled: bool = False
    fcm_token: Optional[str] = Field(None, max_length=512)
    share_anonymized_alerts: bool = True


class BulkDeleteIn(BaseModel):
    field_ids: List[str] = Field(..., min_length=1, max_length=100)


def _default_polygon(lat: float, lon: float, area_acres: float) -> Dict[str, Any]:
    """Create a square GeoJSON polygon around (lat, lon) matching area_acres."""
    area_m2 = max(400.0, area_acres * 4046.8564224)
    half_side_m = math.sqrt(area_m2) / 2.0
    dlat = half_side_m / 111_000.0
    dlon = half_side_m / max(10_000.0, 111_320.0 * math.cos(math.radians(lat)))
    ring = [
        [round(lon - dlon, 6), round(lat - dlat, 6)],
        [round(lon + dlon, 6), round(lat - dlat, 6)],
        [round(lon + dlon, 6), round(lat + dlat, 6)],
        [round(lon - dlon, 6), round(lat + dlat, 6)],
        [round(lon - dlon, 6), round(lat - dlat, 6)],
    ]
    return {"type": "Polygon", "coordinates": [ring]}


def _run_analysis_pipeline(db: SatelliteDB, farm: Dict[str, Any], confirmed_disease: Optional[str] = None,
                           inject_stress: Optional[float] = None) -> Dict[str, Any]:
    sat = retrieve_observations(farm, inject_stress=inject_stress)
    saved_obs = db.save_observations(farm["id"], sat["observations"]) if sat["observations"] else []
    analysis = analyze_farm_stress(db, farm, saved_obs, confirmed_disease=confirmed_disease) if saved_obs else {
        "severity": "Normal",
        "ndvi_current": None,
        "ndvi_baseline": None,
        "ndvi_drop": 0.0,
        "confidence": 0.25,
        "satellite_stress": "Waiting for next usable satellite observation",
        "potential_disease_risk": "Unknown (cloud cover / no scene)",
        "confirmed_diagnosis": confirmed_disease or "None",
        "explanation": [sat.get("fallback_reason") or "Waiting for next usable satellite observation."],
        "disclaimer": "Satellite imagery detects vegetation stress only — it cannot identify a specific disease.",
        "data_source": sat["source"],
    }
    zone_summary = zone_analysis.analyze_field_zones(db, farm, saved_obs, analysis) if saved_obs else {
        "overall_health": "Healthy", "ml_anomaly_score": 0.0, "zones": [], "affected_acres": 0.0, "affected_pct": 0.0
    }
    own_alert = dispatch_own_field_alert(db, farm, analysis, zone_summary) if saved_obs else None
    nb_alerts = dispatch_neighbourhood_alerts(db, farm, analysis) if saved_obs else []
    return {
        "farm": farm,
        "source": sat["source"],
        "data_source": sat["data_source"],
        "status": sat.get("status"),
        "acquired_date": sat.get("acquired_date"),
        "scene_id": sat.get("scene_id"),
        "fallback_reason": sat["fallback_reason"],
        "observations": saved_obs,
        "analysis": analysis,
        "zone_summary": zone_summary,
        "alerts_dispatched": len(nb_alerts) + (1 if own_alert else 0),
    }


@router.get("/status")
def satellite_status(request: Request):
    _require_user(request)
    return integration_status()


@router.get("/locations")
def get_locations(
    request: Request,
    district: Optional[str] = None,
    taluka: Optional[str] = None,
):
    _require_user(request)
    idx = _load_index()
    if not district:
        return {
            "districts": sorted(idx.keys()),
            "talukas_by_district": {d: info["talukas"] for d, info in idx.items()},
        }
    d_key = _norm_district(district)
    if d_key not in idx:
        raise HTTPException(404, detail=dict(message=f"Unknown district: {district}", code="unknown_district"))
    if not taluka:
        return {"district": d_key, "talukas": idx[d_key]["talukas"]}
    t_key = taluka.strip()
    talukas_map = _load_district_villages(d_key)
    if t_key not in talukas_map:
        raise HTTPException(404, detail=dict(message=f"Unknown taluka '{t_key}' in {d_key}.", code="unknown_taluka"))
    return {"district": d_key, "taluka": t_key, "villages": talukas_map[t_key]}


def _nominatim_lookup(query: str) -> Optional[Dict[str, float]]:
    global _LAST_NOMINATIM_TS
    with _NOMINATIM_LOCK:
        wait = 1.0 - (time.time() - _LAST_NOMINATIM_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_NOMINATIM_TS = time.time()
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
        "q": query,
        "format": "json",
        "limit": 1,
    })
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "AgroGeniusAI/1.0 (smart-agriculture-early-warning)"},
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        items = json.loads(resp.read().decode("utf-8"))
    if not items:
        return None
    return {"lat": round(float(items[0]["lat"]), 6), "lon": round(float(items[0]["lon"]), 6)}


@router.get("/geocode")
def geocode_location(
    request: Request,
    district: str,
    taluka: Optional[str] = None,
    village: Optional[str] = None,
):
    _require_user(request)
    parts = [p.strip() for p in (village, taluka, _norm_district(district), "Karnataka", "India") if p and p.strip()]
    query = ", ".join(parts)
    if query in _GEOCODE_CACHE:
        return dict(_GEOCODE_CACHE[query], cached=True)
    try:
        hit = _nominatim_lookup(query)
        if hit:
            res = {"found": True, "lat": hit["lat"], "lon": hit["lon"], "query": query}
            _GEOCODE_CACHE[query] = res
            return dict(res, cached=False)
        return {"found": False, "message": "Location not found on map; keeping current coordinates."}
    except Exception as exc:
        log.warning("Nominatim geocode failed for %r: %s", query, exc)
        return {"found": False, "message": "Could not reach map geocoder; keeping current coordinates."}


@router.get("/farms")
def list_farms(request: Request):
    u = _require_user(request)
    db = get_db()
    farms = db.list_user_farms(u["id"])
    out = []
    for f in farms:
        obs = db.get_observations(f["id"], limit=1)
        anom = db.get_latest_anomaly(f["id"])
        out.append({
            **f,
            "latest_observation": obs[0] if obs else None,
            "latest_anomaly": anom,
        })
    return {"farms": out}


@router.post("/farms")
def register_farm(inp: FarmCreateIn, request: Request, background_tasks: BackgroundTasks):
    u = _require_user(request)
    _rate_limit(f"reg:{u['id']}", max_calls=15, window_s=60)
    if inp.crop not in CROPS:
        raise HTTPException(400, detail=dict(message="Unsupported crop.", code="invalid_crop"))

    idx = _load_index()
    raw_dist = (inp.district or "Davanagere").strip()
    norm_dist = _norm_district(raw_dist)
    taluka = inp.taluka.strip() if inp.taluka and inp.taluka.strip() else None
    village = inp.village.strip() if inp.village and inp.village.strip() else None

    if taluka is not None:
        if norm_dist not in idx or taluka not in idx[norm_dist]["talukas"]:
            raise HTTPException(
                400,
                detail=dict(message="Selected taluka does not belong to the chosen district.", code="invalid_taluka"),
            )

    # Use CITIES coordinate fallback if available, else Davangere
    city_key = raw_dist if raw_dist in CITIES else (norm_dist if norm_dist in CITIES else "Davangere")
    city_info = CITIES[city_key]
    district = norm_dist if norm_dist in idx else city_key

    geojson = inp.boundary_geojson
    calc_area = None
    area_warning = None
    if geojson and geojson.get("type") == "Polygon" and geojson.get("coordinates"):
        ring = geojson["coordinates"][0]
        if len(ring) < 3:
            raise HTTPException(400, detail=dict(message="Polygon needs at least 3 points.", code="bad_polygon"))
        lat, lon = centroid_of_polygon(ring)
        calc_area = polygon_area_acres(ring)
        if inp.area_acres and abs(calc_area - inp.area_acres) > max(1.0, calc_area * 0.35):
            area_warning = (
                f"Entered acreage ({inp.area_acres} ac) differs from drawn polygon area ({calc_area} ac); "
                f"using polygon area {calc_area} ac."
            )
            area_acres = max(0.1, calc_area)
        else:
            area_acres = inp.area_acres or max(0.1, calc_area)
    else:
        lat = inp.centroid_lat if inp.centroid_lat is not None else city_info["lat"]
        lon = inp.centroid_lon if inp.centroid_lon is not None else city_info["lon"]
        area_acres = inp.area_acres or 2.0
        geojson = _default_polygon(lat, lon, area_acres)

    db = get_db()
    farmer_name = (inp.farmer_name or u.get("name") or "").strip() or None
    farm = db.create_farm(
        user_id=u["id"],
        name=inp.name.strip(),
        crop=inp.crop,
        sowing_date=inp.sowing_date,
        area_acres=area_acres,
        centroid_lat=lat,
        centroid_lon=lon,
        boundary_geojson=geojson,
        district=district,
        taluka=taluka,
        village=village,
        farmer_name=farmer_name,
        polygon_area=calc_area,
    )
    # Run initial observation retrieval in background
    background_tasks.add_task(_run_analysis_pipeline, db, farm)
    return {
        "farm": farm,
        "growth_stage": estimate_growth_stage(inp.crop, inp.sowing_date),
        "polygon_area_acres": calc_area,
        "area_warning": area_warning,
        "message": "Farm registered. Initial satellite scan queued.",
    }


@router.delete("/fields/{field_id}")
def delete_field(field_id: str, request: Request):
    u = _require_user(request)
    db = get_db()
    status, deleted = db.delete_farm(field_id, u["id"])
    if status == "not_found":
        raise HTTPException(404, detail=dict(message="Field not found.", code="not_found"))
    if status == "forbidden":
        raise HTTPException(403, detail=dict(message="You do not have permission to delete this field.", code="forbidden"))
    sentinel_provider.invalidate_cache(
        cache_key=deleted["id"],
        lat=deleted["centroid_lat"],
        lon=deleted["centroid_lon"],
    )
    return {"deleted": True, "field_id": field_id}


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: str, request: Request):
    return delete_field(farm_id, request)


@router.post("/fields/bulk-delete")
def bulk_delete_fields(inp: BulkDeleteIn, request: Request):
    u = _require_user(request)
    db = get_db()
    res = db.delete_farms_bulk(inp.field_ids, u["id"])
    for row in res["deleted_rows"]:
        sentinel_provider.invalidate_cache(
            cache_key=row["id"],
            lat=row["centroid_lat"],
            lon=row["centroid_lon"],
        )
    if not res["succeeded"] and res["failed"]:
        reasons = {f["reason"] for f in res["failed"]}
        if "forbidden" in reasons:
            raise HTTPException(403, detail=dict(message="You do not have permission to delete these fields.", code="forbidden"))
        raise HTTPException(404, detail=dict(message="Fields not found.", code="not_found"))
    return {
        "deleted": len(res["succeeded"]),
        "field_ids": res["succeeded"],
        "succeeded": res["succeeded"],
        "failed": res["failed"],
    }


@router.get("/farms/{farm_id}/observations")
def get_farm_observations(farm_id: str, request: Request):
    u = _require_user(request)
    db = get_db()
    farm = db.get_farm(farm_id)
    if not farm or farm["user_id"] != u["id"]:
        raise HTTPException(404, detail=dict(message="Farm not found.", code="not_found"))

    obs = db.get_observations(farm_id, limit=20)
    fallback_reason = None
    sat_status = None
    if not obs:
        sat = retrieve_observations(farm)
        obs = db.save_observations(farm_id, sat["observations"]) if sat["observations"] else []
        fallback_reason = sat["fallback_reason"]
        sat_status = sat.get("status")
        source = sat["source"]
        acquired_date = sat.get("acquired_date")
        scene_id = sat.get("scene_id")
    else:
        source = obs[0]["data_source"]
        acquired_date = obs[0]["acquisition_date"]
        scene_id = (obs[0].get("bands") or {}).get("scene_id")

    anom = db.get_latest_anomaly(farm_id)
    zones = db.get_zones(farm_id)
    return {
        "farm": farm,
        "growth_stage": estimate_growth_stage(farm["crop"], farm["sowing_date"]),
        "observations": obs,
        "latest_anomaly": anom,
        "zones": zones,
        "source": source,
        "data_source": source,
        "acquired_date": acquired_date,
        "scene_id": scene_id,
        "status": sat_status,
        "fallback_reason": fallback_reason,
    }


@router.post("/farms/{farm_id}/analyze")
def analyze_farm(farm_id: str, inp: AnalyzeIn, request: Request):
    u = _require_user(request)
    _rate_limit(f"ana:{u['id']}", max_calls=25, window_s=60)
    db = get_db()
    farm = db.get_farm(farm_id)
    if not farm or farm["user_id"] != u["id"]:
        raise HTTPException(404, detail=dict(message="Farm not found.", code="not_found"))
    return _run_analysis_pipeline(
        db, farm,
        confirmed_disease=inp.confirmed_disease,
        inject_stress=inp.inject_demo_stress,
    )


@router.get("/nearby")
def get_nearby(
    request: Request,
    farm_id: Optional[str] = None,
    lat: Optional[float] = Query(None, ge=-90, le=90),
    lon: Optional[float] = Query(None, ge=-180, le=180),
    radius_m: int = Query(3000, ge=500, le=5000),
):
    u = _require_user(request)
    db = get_db()
    if farm_id:
        farm = db.get_farm(farm_id)
        if not farm or farm["user_id"] != u["id"]:
            raise HTTPException(404, detail=dict(message="Farm not found.", code="not_found"))
        c_lat, c_lon = farm["centroid_lat"], farm["centroid_lon"]
    elif lat is not None and lon is not None:
        c_lat, c_lon = lat, lon
    else:
        farms = db.list_user_farms(u["id"])
        if farms:
            c_lat, c_lon = farms[0]["centroid_lat"], farms[0]["centroid_lon"]
            farm_id = farms[0]["id"]
        else:
            c_lat, c_lon = CITIES["Davangere"]["lat"], CITIES["Davangere"]["lon"]

    return neighbourhood_summary(db, c_lat, c_lon, radius_m=radius_m, exclude_farm_id=farm_id, viewer_user_id=u["id"])


@router.post("/demo/seed")
def seed_demo_neighbourhood(request: Request, farm_id: Optional[str] = None):
    """Create clearly-labelled simulated neighbour farms + a stress hotspot around the user's farm."""
    u = _require_user(request)
    _rate_limit(f"demo:{u['id']}", max_calls=10, window_s=60)
    db = get_db()
    user_farms = db.list_user_farms(u["id"])
    target_farm = db.get_farm(farm_id) if farm_id else (user_farms[0] if user_farms else None)

    if not target_farm:
        # Auto-create a starter farm for the user so demo works in 1 click
        c = CITIES["Davangere"]
        target_farm = db.create_farm(
            user_id=u["id"],
            name="My Paddy Field (Demo)",
            crop="paddy",
            sowing_date="2026-10-15",
            area_acres=2.5,
            centroid_lat=c["lat"],
            centroid_lon=c["lon"],
            boundary_geojson=_default_polygon(c["lat"], c["lon"], 2.5),
            district="Davangere",
            is_demo=True,
        )
        _run_analysis_pipeline(db, target_farm)

    lat, lon = target_farm["centroid_lat"], target_farm["centroid_lon"]
    # Create 3 simulated neighbour farms at ~650m, ~1.4km, ~2.6km
    demo_specs = [
        ("Demo Neighbour North", "paddy", 0.0055, 0.0018, 0.24, None),       # ~650m -> Elevated/High stress
        ("Demo Neighbour East", "tomato", -0.0032, 0.0115, 0.14, None),     # ~1.3km -> Watch/Elevated
        ("Demo Neighbour South", "maize", -0.0190, -0.0090, 0.01, None),    # ~2.3km -> Normal
    ]
    # Use synthetic negative user IDs (-901, -902, -903) for simulated neighbours
    created_neighbours = []
    for idx, (nm, cr, dlat, dlon, stress, conf_dis) in enumerate(demo_specs, start=1):
        n_lat, n_lon = round(lat + dlat, 6), round(lon + dlon, 6)
        nf = db.create_farm(
            user_id=-900 - idx,
            name=nm,
            crop=cr,
            sowing_date="2026-10-10",
            area_acres=3.0,
            centroid_lat=n_lat,
            centroid_lon=n_lon,
            boundary_geojson=_default_polygon(n_lat, n_lon, 3.0),
            district=target_farm["district"],
            is_demo=True,
        )
        _run_analysis_pipeline(db, nf, confirmed_disease=conf_dis, inject_stress=stress)
        created_neighbours.append(nf["id"])

    return {
        "seeded": True,
        "data_source": "simulated_demo",
        "target_farm_id": target_farm["id"],
        "neighbour_count": len(created_neighbours),
        "unread_notifications": db.unread_count(u["id"]),
    }


@router.get("/notifications")
def get_notifications(request: Request):
    u = _require_user(request)
    db = get_db()
    return {
        "notifications": db.list_notifications(u["id"]),
        "unread_count": db.unread_count(u["id"]),
    }


@router.post("/notifications/{notif_id}/read")
def mark_notification_read(notif_id: str, request: Request):
    u = _require_user(request)
    db = get_db()
    if not db.mark_read(notif_id, u["id"]):
        raise HTTPException(404, detail=dict(message="Notification not found.", code="not_found"))
    return {"ok": True, "unread_count": db.unread_count(u["id"])}


@router.post("/notifications/read-all")
def mark_all_notifications_read(request: Request):
    u = _require_user(request)
    db = get_db()
    count = db.mark_all_read(u["id"])
    return {"marked": count, "unread_count": 0}


@router.get("/scheduler/status")
def get_scheduler_status(request: Request):
    _require_user(request)
    return scheduler.scheduler_status()


@router.post("/scheduler/run")
def run_scheduler_now(request: Request):
    _require_user(request)
    return scheduler.run_scheduled_check(get_db())


@router.get("/preferences")
def get_preferences(request: Request):
    u = _require_user(request)
    return get_db().get_prefs(u["id"])


@router.put("/preferences")
def update_preferences(inp: PrefsIn, request: Request):
    u = _require_user(request)
    if inp.min_risk_level not in ("Normal", "Watch", "Elevated", "High"):
        raise HTTPException(400, detail=dict(message="Invalid risk level.", code="invalid_risk"))
    data = inp.model_dump() if hasattr(inp, "model_dump") else inp.dict()
    return get_db().save_prefs(u["id"], data)
