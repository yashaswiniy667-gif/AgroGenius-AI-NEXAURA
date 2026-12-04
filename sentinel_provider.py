"""Real Sentinel-2 L2A NDVI provider via Microsoft Planetary Computer STAC API.

No API key is required for reading from Planetary Computer.
Uses pystac_client, planetary_computer, rasterio, and numpy (imported lazily so
Demonstration Mode works even if geospatial extras are not yet installed).
"""
import logging
import math
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import numpy as np

log = logging.getLogger("agrogenius.satellite.sentinel_provider")

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
CACHE_TTL_SECONDS = 6 * 3600  # 6 hours (Sentinel-2 revisits ~every 5 days)
FETCH_TIMEOUT_SECONDS = 10.0

# SCL classes to mask out: 0=no_data, 1=saturated/defective, 3=cloud_shadow,
# 6=water, 8=cloud_medium, 9=cloud_high, 10=thin_cirrus
_SCL_MASK_CLASSES = {0, 1, 3, 6, 8, 9, 10}

_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def invalidate_cache(cache_key: Optional[str] = None, lat: Optional[float] = None, lon: Optional[float] = None) -> int:
    """Remove cached NDVI entries matching field id or lat/lon prefix."""
    removed = 0
    prefix = f"{round(lat, 5)}:{round(lon, 5)}:" if (lat is not None and lon is not None) else None
    with _CACHE_LOCK:
        if cache_key and cache_key in _CACHE:
            _CACHE.pop(cache_key, None)
            removed += 1
        if prefix:
            for k in [k for k in _CACHE if k.startswith(prefix)]:
                _CACHE.pop(k, None)
                removed += 1
    return removed


def _point_buffer_geojson(lat: float, lon: float, radius_m: float = 100.0) -> Dict[str, Any]:
    dlat = radius_m / 111_000.0
    dlon = radius_m / max(10_000.0, 111_320.0 * math.cos(math.radians(lat)))
    ring = [
        [lon - dlon, lat - dlat],
        [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat],
        [lon - dlon, lat + dlat],
        [lon - dlon, lat - dlat],
    ]
    return {"type": "Polygon", "coordinates": [ring]}


def _search_newest_scene(catalog: Any, geom: Dict[str, Any], max_cloud: float, days_back: int) -> Optional[Any]:
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=days_back)
    time_range = f"{start_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    search = catalog.search(
        collections=[COLLECTION],
        intersects=geom,
        datetime=time_range,
        query={"eo:cloud_cover": {"lte": max_cloud}},
    )
    items = list(search.items())
    if not items:
        return None
    items.sort(key=lambda it: (it.datetime or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    return items[0]


def _read_masked_band(asset_href: str, geom_4326: Dict[str, Any]) -> Tuple[np.ndarray, Any]:
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom

    with rasterio.open(asset_href) as src:
        geom_proj = transform_geom("EPSG:4326", src.crs, geom_4326)
        arr, _ = rio_mask(src, [geom_proj], crop=True, filled=False)
        return arr[0], src.transform


def _fetch_real_sync(
    lat: float,
    lon: float,
    polygon: Optional[Dict[str, Any]],
    max_cloud: float,
    days_back: int,
) -> Dict[str, Any]:
    import planetary_computer
    from pystac_client import Client

    geom = polygon if (polygon and polygon.get("type") == "Polygon" and polygon.get("coordinates")) else _point_buffer_geojson(lat, lon)
    catalog = Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)

    item = _search_newest_scene(catalog, geom, max_cloud=max_cloud, days_back=days_back)
    if item is None and days_back < 60:
        item = _search_newest_scene(catalog, geom, max_cloud=max_cloud, days_back=60)

    if item is None:
        return {
            "status": "no_clear_scene",
            "ndvi_mean": None,
            "ndvi_min": None,
            "ndvi_max": None,
            "cloud_cover_pct": None,
            "acquired_date": None,
            "scene_id": None,
            "source": "sentinel-2-l2a-real",
        }

    signed_item = planetary_computer.sign(item)
    assets = signed_item.assets
    b04_href = assets["B04"].href
    b08_href = assets["B08"].href
    b05_href = assets["B05"].href if "B05" in assets else None
    b11_href = assets["B11"].href if "B11" in assets else None
    scl_href = assets["SCL"].href if "SCL" in assets else None

    b04, _ = _read_masked_band(b04_href, geom)
    b08, _ = _read_masked_band(b08_href, geom)

    b04_f = np.ma.asarray(b04, dtype=np.float64)
    b08_f = np.ma.asarray(b08, dtype=np.float64)

    valid_mask = (~np.ma.getmaskarray(b04_f)) & (~np.ma.getmaskarray(b08_f))

    if scl_href is not None:
        scl, _ = _read_masked_band(scl_href, geom)
        scl_arr = np.asarray(scl)
        # Resize/align SCL (20m) to 10m B04/B08 shape if needed
        if scl_arr.shape != b04_f.shape:
            row_idx = np.linspace(0, scl_arr.shape[0] - 1, b04_f.shape[0]).astype(int)
            col_idx = np.linspace(0, scl_arr.shape[1] - 1, b04_f.shape[1]).astype(int)
            scl_arr = scl_arr[np.ix_(row_idx, col_idx)]
        scl_invalid = np.isin(scl_arr, list(_SCL_MASK_CLASSES))
        valid_mask = valid_mask & (~scl_invalid)

    b04_vals = np.asarray(b04_f)[valid_mask]
    b08_vals = np.asarray(b08_f)[valid_mask]
    denom = b08_vals + b04_vals
    nonzero = np.abs(denom) > 1e-6

    if not np.any(nonzero):
        return {
            "status": "no_clear_scene",
            "ndvi_mean": None,
            "ndvi_min": None,
            "ndvi_max": None,
            "ndre_mean": None,
            "ndmi_mean": None,
            "cloud_cover_pct": float(item.properties.get("eo:cloud_cover", 0.0)),
            "acquired_date": item.datetime.strftime("%Y-%m-%d") if item.datetime else None,
            "scene_id": item.id,
            "source": "sentinel-2-l2a-real",
        }

    ndvi_vals = np.clip((b08_vals[nonzero] - b04_vals[nonzero]) / denom[nonzero], -1.0, 1.0)

    def _optional_index(band_href: Optional[str]) -> Optional[float]:
        if band_href is None:
            return None
        try:
            b_raw, _ = _read_masked_band(band_href, geom)
            b_arr = np.asarray(np.ma.asarray(b_raw, dtype=np.float64))
            if b_arr.shape != b08_f.shape:
                r_i = np.linspace(0, b_arr.shape[0] - 1, b08_f.shape[0]).astype(int)
                c_i = np.linspace(0, b_arr.shape[1] - 1, b08_f.shape[1]).astype(int)
                b_arr = b_arr[np.ix_(r_i, c_i)]
            b_vals = b_arr[valid_mask][nonzero]
            d = b08_vals[nonzero] + b_vals
            ok = np.abs(d) > 1e-6
            if not np.any(ok):
                return None
            return round(float(np.mean(np.clip((b08_vals[nonzero][ok] - b_vals[ok]) / d[ok], -1.0, 1.0))), 4)
        except Exception:
            return None

    ndre_mean = _optional_index(b05_href)
    ndmi_mean = _optional_index(b11_href)

    acq_date = item.datetime.strftime("%Y-%m-%d") if item.datetime else str(item.properties.get("datetime", ""))[:10]
    cloud_pct = round(float(item.properties.get("eo:cloud_cover", 0.0)), 1)

    return {
        "status": "ok",
        "ndvi_mean": round(float(np.mean(ndvi_vals)), 4),
        "ndvi_min": round(float(np.min(ndvi_vals)), 4),
        "ndvi_max": round(float(np.max(ndvi_vals)), 4),
        "ndre_mean": ndre_mean,
        "ndmi_mean": ndmi_mean,
        "cloud_cover_pct": cloud_pct,
        "acquired_date": acq_date,
        "scene_id": item.id,
        "source": "sentinel-2-l2a-real",
    }


def get_latest_ndvi(
    lat: float,
    lon: float,
    polygon: Optional[Dict[str, Any]] = None,
    max_cloud: float = 30.0,
    days_back: int = 30,
    cache_key: Optional[str] = None,
    timeout: float = FETCH_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """Fetch the latest Sentinel-2 L2A NDVI for a field with 6h cache and 10s daemon-thread timeout."""
    key = cache_key or f"{round(lat, 5)}:{round(lon, 5)}:{max_cloud}:{days_back}"
    now = time.time()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            return dict(cached[1], cached=True)

    result_box: Dict[str, Any] = {}
    err_box: Dict[str, BaseException] = {}

    def _worker() -> None:
        try:
            result_box["data"] = _fetch_real_sync(lat, lon, polygon, max_cloud, days_back)
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            err_box["err"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join(timeout=timeout)

    if t.is_alive():
        raise TimeoutError(f"Planetary Computer Sentinel-2 fetch timed out after {timeout:.0f}s")
    if "err" in err_box:
        raise err_box["err"]

    data = result_box["data"]
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), dict(data))
    return dict(data, cached=False)
