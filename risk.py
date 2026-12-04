"""Explainable AI Crop Stress Risk Analysis & Neighbourhood Geospatial Monitoring.

Clearly distinguishes:
1. Satellite-detected vegetation stress (NDVI anomaly)
2. Potential disease risk (contextualized with weather, growth stage, nearby reports)
3. Confirmed disease diagnosis (only from leaf AI verification or farmer report)

Never claims satellite imagery alone can identify a specific disease.
"""
import hashlib
import math
from datetime import date
from typing import Any, Dict, List, Optional

from ..config import CITIES, CROPS
from ..weather import get_weather
from .db import SatelliteDB


RISK_ORDER = {"Normal": 0, "Watch": 1, "Elevated": 2, "High": 3}


def estimate_growth_stage(crop: str, sowing_date_str: str) -> str:
    try:
        sow = date.fromisoformat(sowing_date_str[:10])
    except Exception:
        return "Vegetative"
    days = max(0, (date.today() - sow).days)
    dur_days = CROPS.get(crop, {}).get("duration_weeks", 16) * 7
    pct = days / max(30, dur_days)
    if pct < 0.18:
        return "Seedling / Establishment"
    if pct < 0.55:
        return "Vegetative"
    if pct < 0.80:
        return "Flowering / Reproductive"
    return "Maturation / Harvest"


def _weather_stress_context(district: str, crop: str) -> Dict[str, Any]:
    city = district if district in CITIES else "Davangere"
    try:
        wx = get_weather(city)
        days = wx.get("days", [])[:7]
    except Exception:
        return {"summary": "Weather unavailable", "humidity_high": False, "heat_stress": False,
                "dry_spell": False, "heavy_rain": False, "weather_risk_bonus": 0.0}

    avg_rh = sum(d.get("rh", 65) for d in days) / max(1, len(days))
    max_t = max((d.get("tmax", 30) for d in days), default=30)
    tot_rain = sum(d.get("rain", 0) for d in days)
    humidity_high = avg_rh >= 78
    heat_stress = max_t >= 35
    dry_spell = tot_rain < 4
    heavy_rain = any(d.get("rain", 0) >= 45 for d in days)

    factors = []
    bonus = 0.0
    if humidity_high:
        factors.append(f"High 7-day humidity ({avg_rh:.0f}%) favours fungal/foliar spread")
        bonus += 0.18
    if heavy_rain:
        factors.append("Heavy rain event increases waterlogging & splash-borne pathogen risk")
        bonus += 0.12
    if heat_stress:
        factors.append(f"High daytime heat ({max_t:.0f}°C) can cause abiotic wilting/NDVI drop")
        bonus += 0.08
    if dry_spell and CROPS.get(crop, {}).get("water_need", 0.5) >= 0.6:
        factors.append("Dry spell (<4 mm/7d) may cause moisture stress")
        bonus += 0.08

    return {
        "summary": "; ".join(factors) if factors else "Weather conditions within normal range",
        "humidity_high": humidity_high,
        "heat_stress": heat_stress,
        "dry_spell": dry_spell,
        "heavy_rain": heavy_rain,
        "weather_risk_bonus": round(bonus, 3),
        "source": wx.get("source", "simulated"),
    }


def analyze_farm_stress(
    db: SatelliteDB,
    farm: Dict[str, Any],
    observations: List[Dict[str, Any]],
    confirmed_disease: Optional[str] = None,
) -> Dict[str, Any]:
    """Run explainable stress anomaly detection and risk classification for a farm."""
    clear_obs = [o for o in observations if o.get("quality_flag") == "clear" and o.get("ndvi_mean") is not None]
    used_obs = clear_obs if clear_obs else [o for o in observations if o.get("ndvi_mean") is not None]

    if not used_obs:
        return {
            "severity": "Normal",
            "ndvi_current": None,
            "ndvi_baseline": None,
            "ndvi_drop": 0.0,
            "confidence": 0.25,
            "growth_stage": estimate_growth_stage(farm["crop"], farm["sowing_date"]),
            "satellite_stress": "Insufficient cloud-free satellite observations",
            "potential_disease_risk": "Unknown (cloud cover)",
            "confirmed_diagnosis": confirmed_disease,
            "explanation": ["No clear Sentinel-2 scene available yet; check again after next 5-day revisit."],
            "disclaimer": "Satellite NDVI alone cannot diagnose a specific crop disease.",
        }

    latest = used_obs[0]
    ndvi_cur = float(latest["ndvi_mean"])
    ndvi_base = float(latest.get("ndvi_baseline") or ndvi_cur)
    # Temporal drop: compare against baseline AND previous clear observation if available
    baseline_drop = max(0.0, ndvi_base - ndvi_cur)
    prev_drop = 0.0
    if len(used_obs) >= 2:
        prev_drop = max(0.0, float(used_obs[1]["ndvi_mean"]) - ndvi_cur)
    ndvi_drop = round(max(baseline_drop, prev_drop * 1.1), 4)

    stage = estimate_growth_stage(farm["crop"], farm["sowing_date"])
    wx_ctx = _weather_stress_context(farm["district"], farm["crop"])

    # Nearby confirmed reports within 3 km
    nearby = db.find_nearby_farms(farm["centroid_lat"], farm["centroid_lon"], 3000, exclude_farm_id=farm["id"])
    nearby_confirmed = 0
    nearby_stressed = 0
    for nf in nearby:
        na = db.get_latest_anomaly(nf["id"])
        if na:
            if na.get("confirmed_disease"):
                nearby_confirmed += 1
            if RISK_ORDER.get(na["severity"], 0) >= 2:
                nearby_stressed += 1

    # Composite potential disease risk score (0..1)
    score = min(1.0, (ndvi_drop / 0.28) * 0.55 + wx_ctx["weather_risk_bonus"])
    if stage in ("Vegetative", "Flowering / Reproductive") and ndvi_drop >= 0.10:
        score = min(1.0, score + 0.08)
    if nearby_confirmed > 0:
        score = min(1.0, score + 0.18)
    elif nearby_stressed > 0:
        score = min(1.0, score + 0.08)
    if confirmed_disease:
        score = max(score, 0.82)

    if ndvi_drop < 0.06 and score < 0.28 and not confirmed_disease:
        severity = "Normal"
    elif score < 0.48:
        severity = "Watch"
    elif score < 0.72:
        severity = "Elevated"
    else:
        severity = "High"

    # Confidence indicator based on cloud cover & number of clear scenes
    cloud_penalty = min(0.35, float(latest.get("cloud_cover_pct", 0)) / 100.0)
    scene_bonus = min(0.25, len(clear_obs) * 0.04)
    confidence = round(max(0.35, min(0.95, 0.70 + scene_bonus - cloud_penalty)), 2)

    explanation = []
    if ndvi_drop >= 0.06:
        explanation.append(
            f"NDVI dropped by {ndvi_drop:.2f} (current {ndvi_cur:.2f} vs expected {ndvi_base:.2f}) "
            f"on {latest['acquisition_date']}."
        )
    else:
        explanation.append(f"NDVI ({ndvi_cur:.2f}) is aligned with expected {stage.lower()} baseline ({ndvi_base:.2f}).")
    explanation.append(f"Crop stage: {stage} ({CROPS.get(farm['crop'], {}).get('name', {}).get('en', farm['crop'])}).")
    explanation.append(f"Weather context: {wx_ctx['summary']}.")
    if nearby_confirmed > 0:
        explanation.append(f"{nearby_confirmed} nearby farm(s) within 3 km have confirmed disease reports.")
    elif nearby_stressed > 0:
        explanation.append(f"{nearby_stressed} nearby farm(s) within 3 km show elevated vegetation stress.")
    if latest.get("quality_flag") == "cloudy_low_confidence":
        explanation.append(f"Note: Latest scene had {latest['cloud_cover_pct']}% cloud cover (lower confidence).")

    sat_stress_label = (
        f"Significant vegetation decline (NDVI -{ndvi_drop:.2f})" if ndvi_drop >= 0.12
        else f"Mild vegetation dip (NDVI -{ndvi_drop:.2f})" if ndvi_drop >= 0.06
        else "No unusual vegetation stress detected"
    )
    pot_risk_label = (
        f"{severity} potential disease/abiotic stress risk ({int(score * 100)}%)"
        if severity != "Normal" else "Low / Normal background risk"
    )

    anom_record = db.save_anomaly({
        "farm_id": farm["id"],
        "observation_id": latest["id"],
        "severity": severity,
        "ndvi_drop": ndvi_drop,
        "weather_factor": wx_ctx["summary"],
        "growth_stage": stage,
        "disease_risk_score": round(score, 3),
        "confidence": confidence,
        "explanation": explanation,
        "confirmed_disease": confirmed_disease,
        "data_source": latest["data_source"],
    })

    return {
        "anomaly_id": anom_record["id"],
        "severity": severity,
        "ndvi_current": ndvi_cur,
        "ndvi_baseline": ndvi_base,
        "ndvi_drop": ndvi_drop,
        "disease_risk_score": round(score, 3),
        "confidence": confidence,
        "growth_stage": stage,
        "weather_context": wx_ctx,
        "satellite_stress": sat_stress_label,
        "potential_disease_risk": pot_risk_label,
        "confirmed_diagnosis": confirmed_disease or "None (field inspection / leaf AI photo needed)",
        "explanation": explanation,
        "disclaimer": (
            "Satellite imagery detects vegetation stress only — it cannot identify a specific disease "
            "or distinguish disease from water/nutrient stress alone. Inspect your field and upload a leaf photo."
        ),
        "data_source": latest["data_source"],
        "acquisition_date": latest["acquisition_date"],
        "cloud_cover_pct": latest["cloud_cover_pct"],
    }


def distance_band(distance_m: float) -> str:
    if distance_m <= 500:
        return "Within 500 m"
    if distance_m <= 1000:
        return "Within 1 km"
    if distance_m <= 3000:
        return "Within 3 km"
    return "Within 5 km"


def _privacy_jitter(farm_id: str, lat: float, lon: float) -> tuple[float, float]:
    """Deterministic ~180m privacy offset so exact neighbor farm coordinates are never exposed."""
    h = hashlib.sha256(farm_id.encode("utf-8")).digest()
    angle = (h[0] / 255.0) * 2.0 * math.pi
    offset_m = 120.0 + (h[1] / 255.0) * 140.0
    dlat = (offset_m * math.sin(angle)) / 111_000.0
    dlon = (offset_m * math.cos(angle)) / max(10_000.0, 111_320.0 * math.cos(math.radians(lat)))
    j_lat = round(lat + dlat, 5)
    j_lon = round(lon + dlon, 5)
    if j_lat == round(lat, 5) and j_lon == round(lon, 5):
        j_lat = round(lat + 0.0012, 5)
    return (j_lat, j_lon)


def neighbourhood_summary(
    db: SatelliteDB,
    center_lat: float,
    center_lon: float,
    radius_m: int = 3000,
    exclude_farm_id: Optional[str] = None,
    viewer_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Return privacy-preserving nearby farm hotspots and risk summary."""
    nearby = db.find_nearby_farms(center_lat, center_lon, radius_m, exclude_farm_id=exclude_farm_id)
    hotspots = []
    counts = {"Normal": 0, "Watch": 0, "Elevated": 0, "High": 0}
    max_sev = "Normal"

    for nf in nearby:
        anom = db.get_latest_anomaly(nf["id"])
        obs = db.get_observations(nf["id"], limit=1)
        sev = anom["severity"] if anom else "Normal"
        counts[sev] = counts.get(sev, 0) + 1
        if RISK_ORDER.get(sev, 0) > RISK_ORDER.get(max_sev, 0):
            max_sev = sev

        # Privacy: never expose other farmers' exact coordinates or farm names
        is_own = viewer_user_id is not None and nf["user_id"] == viewer_user_id
        j_lat, j_lon = (nf["centroid_lat"], nf["centroid_lon"]) if is_own else _privacy_jitter(
            nf["id"], nf["centroid_lat"], nf["centroid_lon"]
        )
        hotspots.append({
            "hotspot_id": f"hs_{nf['id'][:8]}",
            "is_own": is_own,
            "crop": nf["crop"],
            "crop_name": CROPS.get(nf["crop"], {}).get("name", {}).get("en", nf["crop"]),
            "distance_m": nf["distance_m"],
            "distance_band": distance_band(nf["distance_m"]),
            "approx_lat": j_lat,
            "approx_lon": j_lon,
            "severity": sev,
            "ndvi_current": obs[0]["ndvi_mean"] if obs else None,
            "ndvi_drop": anom["ndvi_drop"] if anom else 0.0,
            "acquisition_date": obs[0]["acquisition_date"] if obs else None,
            "data_source": (anom or (obs[0] if obs else {})).get("data_source", "simulated_demo"),
            "confirmed_disease": anom.get("confirmed_disease") if anom else None,
        })

    return {
        "radius_m": radius_m,
        "total_nearby_farms": len(hotspots),
        "risk_counts": counts,
        "overall_neighbourhood_risk": max_sev,
        "hotspots": hotspots,
        "privacy_note": "Nearby farm locations are anonymized (~150-250m offset) and farmer identities are hidden.",
    }
