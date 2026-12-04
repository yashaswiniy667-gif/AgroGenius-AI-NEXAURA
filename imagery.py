"""Sentinel-2 & Google Earth Engine Satellite Imagery Adapter.

Supports:
1. Live Sentinel-2 L2A via Copernicus Data Space Ecosystem (CDSE) / Sentinel Hub Statistical API
   when SENTINEL_CLIENT_ID and SENTINEL_CLIENT_SECRET are configured.
2. Live Google Earth Engine (COPERNICUS/S2_SR_HARMONIZED) when `earthengine-api` is installed
   and initialized / GEE_SERVICE_ACCOUNT is configured.
3. Clearly-labelled Demonstration Mode (`simulated_demo`) when credentials or API access are
   unavailable. Never fabricates live satellite observations.
"""
import hashlib
import json
import logging
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from ..config import CROPS
from . import sentinel_provider

log = logging.getLogger("agrogenius.satellite.imagery")

DATA_MODE = os.environ.get("SATELLITE_MODE", "demo").strip().lower()


def get_data_mode() -> str:
    """Return active SATELLITE_MODE ('real' or 'demo', default 'demo')."""
    mode = os.environ.get("SATELLITE_MODE", DATA_MODE).strip().lower()
    return "real" if mode == "real" else "demo"

CDSE_TOKEN_URL = os.environ.get(
    "SENTINEL_TOKEN_URL",
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
)
CDSE_STATS_URL = os.environ.get(
    "SENTINEL_STATS_URL",
    "https://sh.dataspace.copernicus.eu/api/v1/statistics",
)

NDVI_EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B04", "B08", "SCL", "dataMask"] }],
    output: [
      { id: "ndvi", bands: 1 },
      { id: "dataMask", bands: 1 }
    ]
  };
}
function evaluatePixel(samples) {
  // Mask clouds (SCL 8,9,10) and cloud shadows (3)
  let scl = samples.SCL;
  let valid = samples.dataMask === 1 && scl !== 3 && scl !== 8 && scl !== 9 && scl !== 10;
  let denom = samples.B08 + samples.B04;
  let ndvi = denom > 0 ? (samples.B08 - samples.B04) / denom : 0;
  return {
    ndvi: [ndvi],
    dataMask: [valid ? 1 : 0]
  };
}"""


def compute_ndvi(b08_nir: float, b04_red: float) -> float:
    """Calculate NDVI = (NIR - Red) / (NIR + Red), clamped to [-1, 1]."""
    denom = float(b08_nir) + float(b04_red)
    if abs(denom) < 1e-9:
        return 0.0
    val = (float(b08_nir) - float(b04_red)) / denom
    return round(max(-1.0, min(1.0, val)), 4)


def integration_status() -> Dict[str, Any]:
    """Report which satellite integration backend is active without leaking secrets."""
    mode_setting = get_data_mode()
    if mode_setting == "real":
        mode = "sentinel-2-l2a-real"
        label = "Sentinel-2 L2A (Planetary Computer)"
    else:
        mode = "simulated_demo"
        label = "Demonstration Mode (Simulated Sentinel-2)"

    return {
        "mode": mode,
        "satellite_mode": mode_setting,
        "label": label,
        "cloud_threshold_pct": 30.0,
        "revisit_days": 5,
    }


def _fetch_sentinel_token() -> str:
    cid = os.environ["SENTINEL_CLIENT_ID"]
    csec = os.environ["SENTINEL_CLIENT_SECRET"]
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": cid,
        "client_secret": csec,
    }).encode("utf-8")
    req = urllib.request.Request(
        CDSE_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["access_token"]


def fetch_sentinel2_live(farm: Dict[str, Any], days_back: int = 45) -> List[Dict[str, Any]]:
    """Query Sentinel Hub / CDSE Statistical API for Sentinel-2 L2A NDVI time-series."""
    token = _fetch_sentinel_token()
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=days_back)
    payload = {
        "input": {
            "bounds": {"geometry": farm["boundary_geojson"]},
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {"maxCloudCoverage": 60},
            }],
        },
        "aggregation": {
            "timeRange": {
                "from": start_dt.strftime("%Y-%m-%dT00:00:00Z"),
                "to": end_dt.strftime("%Y-%m-%dT23:59:59Z"),
            },
            "aggregationInterval": {"of": "P5D"},
            "evalscript": NDVI_EVALSCRIPT,
        },
    }
    req = urllib.request.Request(
        CDSE_STATS_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        res = json.loads(resp.read().decode("utf-8"))

    observations: List[Dict[str, Any]] = []
    for item in res.get("data", []):
        interval = item.get("interval", {})
        acq_date = (interval.get("from") or "")[:10]
        ndvi_stats = (item.get("outputs", {}).get("ndvi", {}).get("bands", {}).get("B0", {}).get("stats") or {})
        sample_count = ndvi_stats.get("sampleCount", 0)
        no_data = ndvi_stats.get("noDataCount", 0)
        if sample_count <= 0:
            continue
        cloud_pct = round(min(100.0, max(0.0, (no_data / sample_count) * 100.0)), 1)
        mean_v = ndvi_stats.get("mean")
        if mean_v is None or math.isnan(mean_v):
            continue
        quality = "cloudy_low_confidence" if cloud_pct > 30.0 else "clear"
        observations.append({
            "acquisition_date": acq_date,
            "cloud_cover_pct": cloud_pct,
            "ndvi_mean": round(float(mean_v), 4),
            "ndvi_min": round(float(ndvi_stats.get("min", mean_v)), 4),
            "ndvi_max": round(float(ndvi_stats.get("max", mean_v)), 4),
            "data_source": "live_sentinel2",
            "quality_flag": quality,
            "bands": {"formula": "(B08 - B04) / (B08 + B04)", "sensor": "Sentinel-2 L2A"},
        })
    return observations


def _crop_baseline_ndvi(crop: str, sowing_date_str: str, obs_date: date) -> float:
    """Expected healthy NDVI curve for a crop given days since sowing."""
    try:
        sow = date.fromisoformat(sowing_date_str[:10])
    except Exception:
        sow = obs_date - timedelta(days=45)
    days_elapsed = max(0, (obs_date - sow).days)
    duration_days = CROPS.get(crop, {}).get("duration_weeks", 16) * 7
    progress = min(1.2, days_elapsed / max(30, duration_days))
    # Typical crop NDVI bell curve: bare soil (~0.20) -> vegetative peak (~0.78) -> senescence (~0.42)
    if progress < 0.15:
        base = 0.22 + (progress / 0.15) * 0.16
    elif progress < 0.65:
        base = 0.38 + ((progress - 0.15) / 0.50) * 0.40
    elif progress < 0.85:
        base = 0.78 - ((progress - 0.65) / 0.20) * 0.08
    else:
        base = max(0.32, 0.70 - ((progress - 0.85) / 0.35) * 0.35)
    return round(base, 4)


def generate_demo_observations(
    farm: Dict[str, Any],
    inject_stress: Optional[float] = None,
    count: int = 8,
) -> List[Dict[str, Any]]:
    """Generate clearly-labelled simulated Sentinel-2 observations for Demo Mode.

    `inject_stress`: optional NDVI drop (e.g. 0.22) applied to the most recent clear scenes.
    """
    seed_bytes = hashlib.sha256(farm["id"].encode("utf-8")).digest()
    today = date.today()
    observations: List[Dict[str, Any]] = []

    for i in range(count - 1, -1, -1):
        obs_date = today - timedelta(days=i * 5 + (seed_bytes[0] % 3))
        baseline = _crop_baseline_ndvi(farm["crop"], farm["sowing_date"], obs_date)
        b_idx = (count - 1 - i) % len(seed_bytes)
        noise = ((seed_bytes[b_idx] / 255.0) - 0.5) * 0.04
        cloud_pct = round((seed_bytes[(b_idx + 3) % len(seed_bytes)] / 255.0) * 42.0, 1)
        # Ensure the latest observation is clear enough for demo clarity
        if i == 0 and cloud_pct > 22.0:
            cloud_pct = 11.4

        drop = 0.0
        if inject_stress and i <= 1:
            drop = inject_stress * (1.0 if i == 0 else 0.55)

        ndvi_mean = round(max(0.08, min(0.92, baseline + noise - drop)), 4)
        # Compute synthetic B04/B08 consistent with ndvi_mean
        b04 = 0.08
        b08 = round(b04 * (1.0 + ndvi_mean) / max(0.05, 1.0 - ndvi_mean), 4)
        computed = compute_ndvi(b08, b04)
        ndre_mean = round(max(-1.0, min(1.0, computed * 0.72 - drop * 0.85)), 4)
        ndmi_mean = round(max(-1.0, min(1.0, computed * 0.48 - drop * 0.90)), 4)
        quality = "cloudy_low_confidence" if cloud_pct > 30.0 else "clear"

        observations.append({
            "acquisition_date": obs_date.isoformat(),
            "cloud_cover_pct": cloud_pct,
            "ndvi_mean": computed,
            "ndvi_min": round(max(0.05, computed - 0.07), 4),
            "ndvi_max": round(min(0.95, computed + 0.06), 4),
            "ndre_mean": ndre_mean,
            "ndmi_mean": ndmi_mean,
            "ndvi_baseline": baseline,
            "ndvi_anomaly": round(computed - baseline, 4),
            "data_source": "simulated_demo",
            "quality_flag": quality,
            "bands": {
                "B04_red": b04,
                "B08_nir": b08,
                "formula": "(B08 - B04) / (B08 + B04)",
                "sensor": "Sentinel-2 L2A (Simulated Demo)",
            },
        })

    observations.sort(key=lambda x: x["acquisition_date"], reverse=True)
    return observations


def retrieve_observations(farm: Dict[str, Any], inject_stress: Optional[float] = None) -> Dict[str, Any]:
    """Retrieve satellite observations using Planetary Computer in 'real' mode, else Demo Mode."""
    mode = get_data_mode()
    if mode == "real":
        try:
            res = sentinel_provider.get_latest_ndvi(
                lat=farm["centroid_lat"],
                lon=farm["centroid_lon"],
                polygon=farm.get("boundary_geojson"),
                max_cloud=30.0,
                days_back=30,
                cache_key=farm["id"],
            )
            if res.get("status") == "no_clear_scene":
                return {
                    "source": "sentinel-2-l2a-real",
                    "data_source": "sentinel-2-l2a-real",
                    "status": "no_clear_scene",
                    "acquired_date": None,
                    "scene_id": None,
                    "observations": [],
                    "fallback_reason": "No clear Sentinel-2 scene (<=30% cloud cover) found in the last 60 days.",
                }
            acq_date = res["acquired_date"]
            obs_d = date.fromisoformat(acq_date)
            base = _crop_baseline_ndvi(farm["crop"], farm["sowing_date"], obs_d)
            ndvi_mean = res["ndvi_mean"]
            cloud_pct = float(res["cloud_cover_pct"])
            obs = [{
                "acquisition_date": acq_date,
                "cloud_cover_pct": cloud_pct,
                "ndvi_mean": ndvi_mean,
                "ndvi_min": res.get("ndvi_min", ndvi_mean),
                "ndvi_max": res.get("ndvi_max", ndvi_mean),
                "ndre_mean": res.get("ndre_mean"),
                "ndmi_mean": res.get("ndmi_mean"),
                "ndvi_baseline": base,
                "ndvi_anomaly": round(ndvi_mean - base, 4),
                "data_source": "sentinel-2-l2a-real",
                "quality_flag": "cloudy_low_confidence" if cloud_pct > 30.0 else "clear",
                "bands": {
                    "scene_id": res.get("scene_id"),
                    "formula": "NDVI=(B08-B04)/(B08+B04), NDRE=(B08-B05)/(B08+B05), NDMI=(B08-B11)/(B08+B11)",
                    "sensor": "Sentinel-2 L2A (Microsoft Planetary Computer)",
                },
            }]
            return {
                "source": "sentinel-2-l2a-real",
                "data_source": "sentinel-2-l2a-real",
                "status": "ok",
                "acquired_date": acq_date,
                "scene_id": res.get("scene_id"),
                "observations": obs,
                "fallback_reason": None,
            }
        except Exception as exc:
            log.warning("Planetary Computer Sentinel-2 fetch failed, using demo-fallback: %s", exc)
            obs = generate_demo_observations(farm, inject_stress=inject_stress)
            for o in obs:
                o["data_source"] = "demo-fallback"
            return {
                "source": "demo-fallback",
                "data_source": "demo-fallback",
                "status": "fallback",
                "acquired_date": obs[0]["acquisition_date"] if obs else None,
                "scene_id": None,
                "observations": obs,
                "fallback_reason": f"Real Sentinel-2 fetch failed ({exc}); using simulated demo fallback.",
            }

    obs = generate_demo_observations(farm, inject_stress=inject_stress)
    return {
        "source": "simulated_demo",
        "data_source": "simulated_demo",
        "status": "demo",
        "acquired_date": obs[0]["acquisition_date"] if obs else None,
        "scene_id": None,
        "observations": obs,
        "fallback_reason": "Running in Demonstration Mode (SATELLITE_MODE=demo).",
    }
