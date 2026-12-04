"""SQLite geospatial storage for the Satellite Early Warning System.

Stores registered farms, boundaries (GeoJSON), satellite observations,
stress anomalies, neighbourhood alerts/notifications, and farmer preferences.
Uses lat/lon bounding-box indexes + exact Haversine distance filtering.
"""
import json
import math
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import DATA_DIR


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in metres between two WGS84 points."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def polygon_area_acres(coords: List[List[float]]) -> float:
    """Compute approximate geodesic polygon area in acres from [[lat, lon], ...] or [[lon, lat], ...].

    Expects GeoJSON-style [lon, lat] pairs. Returns >= 0.1 acres for valid polygons.
    """
    if not coords or len(coords) < 3:
        return 0.0
    # Ensure closed ring
    ring = list(coords)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    lat0 = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
    m_per_lat = 111_132.92 - 559.82 * math.cos(2 * math.radians(lat0))
    m_per_lon = 111_412.84 * math.cos(math.radians(lat0))
    area_m2 = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = ring[i][0] * m_per_lon, ring[i][1] * m_per_lat
        x2, y2 = ring[i + 1][0] * m_per_lon, ring[i + 1][1] * m_per_lat
        area_m2 += x1 * y2 - x2 * y1
    area_m2 = abs(area_m2) / 2.0
    return round(area_m2 / 4046.8564224, 2)


def centroid_of_polygon(coords: List[List[float]]) -> tuple[float, float]:
    """Return (lat, lon) centroid of a GeoJSON [lon, lat] ring."""
    ring = coords[:-1] if len(coords) > 1 and coords[0] == coords[-1] else coords
    if not ring:
        return (0.0, 0.0)
    lon = sum(p[0] for p in ring) / len(ring)
    lat = sum(p[1] for p in ring) / len(ring)
    return (round(lat, 6), round(lon, 6))


class SatelliteDB:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path or (DATA_DIR / "satellite.db"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _init_schema(self):
        with self._conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS farms (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    crop TEXT NOT NULL,
                    sowing_date TEXT NOT NULL,
                    area_acres REAL NOT NULL,
                    area_ha REAL NOT NULL,
                    centroid_lat REAL NOT NULL,
                    centroid_lon REAL NOT NULL,
                    boundary_geojson TEXT NOT NULL,
                    district TEXT NOT NULL,
                    taluka TEXT,
                    village TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_farms_user ON farms(user_id);
                CREATE INDEX IF NOT EXISTS idx_farms_geo ON farms(centroid_lat, centroid_lon);

                CREATE TABLE IF NOT EXISTS satellite_observations (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL,
                    acquisition_date TEXT NOT NULL,
                    cloud_cover_pct REAL NOT NULL,
                    ndvi_mean REAL,
                    ndvi_min REAL,
                    ndvi_max REAL,
                    ndre_mean REAL,
                    ndmi_mean REAL,
                    ndvi_baseline REAL,
                    ndvi_anomaly REAL,
                    data_source TEXT NOT NULL,
                    quality_flag TEXT NOT NULL,
                    bands_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(farm_id) REFERENCES farms(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_obs_farm_date ON satellite_observations(farm_id, acquisition_date DESC);

                CREATE TABLE IF NOT EXISTS stress_anomalies (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL,
                    observation_id TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    ndvi_drop REAL NOT NULL,
                    weather_factor TEXT NOT NULL,
                    growth_stage TEXT NOT NULL,
                    disease_risk_score REAL NOT NULL,
                    confidence REAL NOT NULL,
                    explanation_json TEXT NOT NULL,
                    confirmed_disease TEXT,
                    data_source TEXT NOT NULL,
                    FOREIGN KEY(farm_id) REFERENCES farms(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_anom_farm ON stress_anomalies(farm_id, detected_at DESC);

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    target_farm_id TEXT NOT NULL,
                    source_anomaly_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    affected_crop TEXT NOT NULL,
                    approx_distance_m INTEGER NOT NULL,
                    observation_summary TEXT NOT NULL,
                    recommended_action TEXT NOT NULL,
                    field_name TEXT,
                    village TEXT,
                    taluka TEXT,
                    district TEXT,
                    crop_key TEXT,
                    ndvi_drop REAL,
                    acquired_date TEXT,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    data_source TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, target_farm_id, source_anomaly_id)
                );
                CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read, created_at DESC);

                CREATE TABLE IF NOT EXISTS notification_prefs (
                    user_id INTEGER PRIMARY KEY,
                    radius_m INTEGER NOT NULL DEFAULT 3000,
                    min_risk_level TEXT NOT NULL DEFAULT 'Watch',
                    in_app_enabled INTEGER NOT NULL DEFAULT 1,
                    push_enabled INTEGER NOT NULL DEFAULT 0,
                    fcm_token TEXT,
                    share_anonymized_alerts INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS field_stress_zones (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL,
                    anomaly_id TEXT NOT NULL,
                    zone_name TEXT NOT NULL,
                    ndvi REAL,
                    ndre REAL,
                    ndmi REAL,
                    affected_acres REAL NOT NULL DEFAULT 0.0,
                    affected_pct REAL NOT NULL DEFAULT 0.0,
                    warning_level TEXT NOT NULL,
                    hypothesis TEXT NOT NULL,
                    zone_geojson TEXT NOT NULL,
                    observation_date TEXT NOT NULL,
                    data_source TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(farm_id) REFERENCES farms(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_zones_farm ON field_stress_zones(farm_id, created_at DESC);
            """)
            cols = {r["name"] for r in c.execute("PRAGMA table_info(farms)").fetchall()}
            if "taluka" not in cols:
                c.execute("ALTER TABLE farms ADD COLUMN taluka TEXT")
            if "village" not in cols:
                c.execute("ALTER TABLE farms ADD COLUMN village TEXT")
            if "farmer_name" not in cols:
                c.execute("ALTER TABLE farms ADD COLUMN farmer_name TEXT")
            if "polygon_area_acres" not in cols:
                c.execute("ALTER TABLE farms ADD COLUMN polygon_area_acres REAL")

            ocols = {r["name"] for r in c.execute("PRAGMA table_info(satellite_observations)").fetchall()}
            if "ndre_mean" not in ocols:
                c.execute("ALTER TABLE satellite_observations ADD COLUMN ndre_mean REAL")
            if "ndmi_mean" not in ocols:
                c.execute("ALTER TABLE satellite_observations ADD COLUMN ndmi_mean REAL")

            ncols = {r["name"] for r in c.execute("PRAGMA table_info(notifications)").fetchall()}
            for col_name, col_type in (
                ("field_name", "TEXT"),
                ("farmer_name", "TEXT"),
                ("village", "TEXT"),
                ("taluka", "TEXT"),
                ("district", "TEXT"),
                ("crop_key", "TEXT"),
                ("ndvi_drop", "REAL"),
                ("acquired_date", "TEXT"),
                ("affected_area_acres", "REAL"),
                ("affected_pct", "REAL"),
                ("possible_cause", "TEXT"),
            ):
                if col_name not in ncols:
                    c.execute(f"ALTER TABLE notifications ADD COLUMN {col_name} {col_type}")

    # ---- Farms ----
    def create_farm(self, user_id: int, name: str, crop: str, sowing_date: str,
                    area_acres: float, centroid_lat: float, centroid_lon: float,
                    boundary_geojson: Dict[str, Any], district: str, is_demo: bool = False,
                    taluka: Optional[str] = None, village: Optional[str] = None,
                    farmer_name: Optional[str] = None, polygon_area: Optional[float] = None) -> Dict[str, Any]:
        fid = uuid.uuid4().hex[:16]
        now = _now_iso()
        area_ha = round(area_acres * 0.404686, 2)
        with self._conn() as c:
            c.execute(
                """INSERT INTO farms(id, user_id, name, farmer_name, crop, sowing_date, area_acres, area_ha,
                   polygon_area_acres, centroid_lat, centroid_lon, boundary_geojson, district, taluka, village,
                   is_demo, created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (fid, user_id, name, farmer_name, crop, sowing_date, round(area_acres, 2), area_ha,
                 round(polygon_area, 2) if polygon_area is not None else None,
                 centroid_lat, centroid_lon, json.dumps(boundary_geojson), district,
                 taluka, village, 1 if is_demo else 0, now, now)
            )
        return self.get_farm(fid)

    def _row_to_farm(self, r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        d["boundary_geojson"] = json.loads(d["boundary_geojson"])
        d["is_demo"] = bool(d["is_demo"])
        return d

    def get_farm(self, farm_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM farms WHERE id=?", (farm_id,)).fetchone()
        return self._row_to_farm(r) if r else None

    def list_user_farms(self, user_id: int) -> List[Dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM farms WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
        return [self._row_to_farm(r) for r in rows]

    def _delete_farm_in_tx(self, c: sqlite3.Connection, farm_id: str, user_id: int) -> None:
        c.execute(
            """DELETE FROM notifications
               WHERE target_farm_id=?
                  OR source_anomaly_id IN (SELECT id FROM stress_anomalies WHERE farm_id=?)""",
            (farm_id, farm_id),
        )
        c.execute("DELETE FROM field_stress_zones WHERE farm_id=?", (farm_id,))
        c.execute("DELETE FROM stress_anomalies WHERE farm_id=?", (farm_id,))
        c.execute("DELETE FROM satellite_observations WHERE farm_id=?", (farm_id,))
        c.execute("DELETE FROM farms WHERE id=? AND user_id=?", (farm_id, user_id))

    def delete_farm(self, farm_id: str, user_id: int) -> tuple[str, Optional[Dict[str, Any]]]:
        """Atomically delete a farm and its observations, anomalies, and alerts.
        Returns ('ok', row), ('not_found', None), or ('forbidden', None)."""
        with self._conn() as c:
            row = c.execute(
                "SELECT id, user_id, centroid_lat, centroid_lon FROM farms WHERE id=?",
                (farm_id,),
            ).fetchone()
            if not row:
                return ("not_found", None)
            if row["user_id"] != user_id:
                return ("forbidden", None)
            self._delete_farm_in_tx(c, farm_id, user_id)
            return ("ok", dict(row))

    def delete_farms_bulk(self, farm_ids: List[str], user_id: int) -> Dict[str, Any]:
        """Bulk delete in a single transaction, returning succeeded and failed ids."""
        unique_ids = list(dict.fromkeys(fid for fid in farm_ids if fid))
        if not unique_ids:
            return {"succeeded": [], "failed": [], "deleted_rows": []}
        placeholders = ",".join("?" for _ in unique_ids)
        with self._conn() as c:
            rows = c.execute(
                f"SELECT id, user_id, centroid_lat, centroid_lon FROM farms WHERE id IN ({placeholders})",
                unique_ids,
            ).fetchall()
            by_id = {r["id"]: dict(r) for r in rows}
            succeeded: List[str] = []
            failed: List[Dict[str, str]] = []
            deleted_rows: List[Dict[str, Any]] = []
            for fid in unique_ids:
                row = by_id.get(fid)
                if not row:
                    failed.append({"id": fid, "reason": "not_found"})
                elif row["user_id"] != user_id:
                    failed.append({"id": fid, "reason": "forbidden"})
                else:
                    self._delete_farm_in_tx(c, fid, user_id)
                    succeeded.append(fid)
                    deleted_rows.append(row)
            return {"succeeded": succeeded, "failed": failed, "deleted_rows": deleted_rows}

    def find_nearby_farms(self, lat: float, lon: float, radius_m: float, exclude_farm_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Bounding-box SQLite index pre-filter followed by exact Haversine distance."""
        dlat = radius_m / 111_000.0
        dlon = radius_m / max(10_000.0, 111_320.0 * math.cos(math.radians(lat)))
        with self._conn() as c:
            rows = c.execute(
                """SELECT * FROM farms
                   WHERE centroid_lat BETWEEN ? AND ?
                     AND centroid_lon BETWEEN ? AND ?""",
                (lat - dlat, lat + dlat, lon - dlon, lon + dlon)
            ).fetchall()
        out = []
        for r in rows:
            if exclude_farm_id and r["id"] == exclude_farm_id:
                continue
            dist = haversine_m(lat, lon, r["centroid_lat"], r["centroid_lon"])
            if dist <= radius_m:
                f = self._row_to_farm(r)
                f["distance_m"] = round(dist)
                out.append(f)
        out.sort(key=lambda x: x["distance_m"])
        return out

    # ---- Observations ----
    def save_observations(self, farm_id: str, obs_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        now = _now_iso()
        saved = []
        with self._conn() as c:
            for o in obs_list:
                oid = o.get("id") or uuid.uuid4().hex[:16]
                # Avoid duplicate acquisition_date + data_source for same farm
                c.execute(
                    "DELETE FROM satellite_observations WHERE farm_id=? AND acquisition_date=? AND data_source=?",
                    (farm_id, o["acquisition_date"], o["data_source"])
                )
                c.execute(
                    """INSERT INTO satellite_observations
                       (id, farm_id, acquisition_date, cloud_cover_pct, ndvi_mean, ndvi_min, ndvi_max,
                        ndre_mean, ndmi_mean, ndvi_baseline, ndvi_anomaly, data_source, quality_flag, bands_json, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (oid, farm_id, o["acquisition_date"], o["cloud_cover_pct"],
                     o.get("ndvi_mean"), o.get("ndvi_min"), o.get("ndvi_max"),
                     o.get("ndre_mean"), o.get("ndmi_mean"),
                     o.get("ndvi_baseline"), o.get("ndvi_anomaly"),
                     o["data_source"], o["quality_flag"], json.dumps(o.get("bands", {})), now)
                )
                saved.append(dict(o, id=oid, farm_id=farm_id, created_at=now))
        return saved

    def get_observations(self, farm_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM satellite_observations WHERE farm_id=? ORDER BY acquisition_date DESC LIMIT ?",
                (farm_id, limit)
            ).fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d["bands"] = json.loads(d.pop("bands_json"))
            res.append(d)
        return res

    # ---- Anomalies ----
    def save_anomaly(self, anom: Dict[str, Any]) -> Dict[str, Any]:
        aid = anom.get("id") or uuid.uuid4().hex[:16]
        now = _now_iso()
        with self._conn() as c:
            c.execute(
                """INSERT INTO stress_anomalies
                   (id, farm_id, observation_id, detected_at, severity, ndvi_drop, weather_factor,
                    growth_stage, disease_risk_score, confidence, explanation_json, confirmed_disease, data_source)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (aid, anom["farm_id"], anom["observation_id"], now, anom["severity"],
                 anom["ndvi_drop"], anom["weather_factor"], anom["growth_stage"],
                 anom["disease_risk_score"], anom["confidence"],
                 json.dumps(anom["explanation"]), anom.get("confirmed_disease"), anom["data_source"])
            )
        return dict(anom, id=aid, detected_at=now)

    def get_latest_anomaly(self, farm_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as c:
            r = c.execute(
                "SELECT * FROM stress_anomalies WHERE farm_id=? ORDER BY detected_at DESC LIMIT 1",
                (farm_id,)
            ).fetchone()
        if not r:
            return None
        d = dict(r)
        d["explanation"] = json.loads(d.pop("explanation_json"))
        return d

    # ---- Field Stress Zones ----
    def save_zones(self, farm_id: str, anomaly_id: str, zones: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        now = _now_iso()
        saved = []
        with self._conn() as c:
            if not c.execute("SELECT 1 FROM farms WHERE id=?", (farm_id,)).fetchone():
                return []
            c.execute("DELETE FROM field_stress_zones WHERE farm_id=?", (farm_id,))
            for z in zones:
                zid = uuid.uuid4().hex[:16]
                c.execute(
                    """INSERT INTO field_stress_zones
                       (id, farm_id, anomaly_id, zone_name, ndvi, ndre, ndmi, affected_acres, affected_pct,
                        warning_level, hypothesis, zone_geojson, observation_date, data_source, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (zid, farm_id, anomaly_id, z["zone_name"], z.get("ndvi"), z.get("ndre"), z.get("ndmi"),
                     z.get("affected_acres", 0.0), z.get("affected_pct", 0.0), z["warning_level"],
                     z["hypothesis"], json.dumps(z["zone_geojson"]), z["observation_date"], z["data_source"], now)
                )
                saved.append(dict(z, id=zid, farm_id=farm_id, anomaly_id=anomaly_id, created_at=now))
        return saved

    def get_zones(self, farm_id: str) -> List[Dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM field_stress_zones WHERE farm_id=? ORDER BY zone_name ASC",
                (farm_id,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["zone_geojson"] = json.loads(d["zone_geojson"])
            out.append(d)
        return out

    def list_all_farms(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM farms WHERE user_id > 0 ORDER BY created_at DESC").fetchall()
        return [self._row_to_farm(r) for r in rows]

    # ---- Notifications & Preferences ----
    def create_notification(self, notif: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        nid = uuid.uuid4().hex[:16]
        now = _now_iso()
        try:
            with self._conn() as c:
                c.execute(
                    """INSERT INTO notifications
                       (id, user_id, target_farm_id, source_anomaly_id, title, message, risk_level,
                        affected_crop, approx_distance_m, observation_summary, recommended_action,
                        field_name, farmer_name, village, taluka, district, crop_key, ndvi_drop,
                        acquired_date, affected_area_acres, affected_pct, possible_cause,
                        is_read, data_source, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)""",
                    (nid, notif["user_id"], notif["target_farm_id"], notif["source_anomaly_id"],
                     notif["title"], notif["message"], notif["risk_level"], notif["affected_crop"],
                     notif["approx_distance_m"], notif["observation_summary"],
                     notif["recommended_action"], notif.get("field_name"), notif.get("farmer_name"),
                     notif.get("village"), notif.get("taluka"), notif.get("district"), notif.get("crop_key"),
                     notif.get("ndvi_drop"), notif.get("acquired_date"),
                     notif.get("affected_area_acres"), notif.get("affected_pct"), notif.get("possible_cause"),
                     notif["data_source"], now)
                )
            return dict(notif, id=nid, is_read=False, created_at=now)
        except sqlite3.IntegrityError:
            # Duplicate notification for the same anomaly and target farm
            return None

    def list_notifications(self, user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["is_read"] = bool(d["is_read"])
            out.append(d)
        return out

    def unread_count(self, user_id: int) -> int:
        with self._conn() as c:
            r = c.execute("SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND is_read=0", (user_id,)).fetchone()
        return int(r["n"]) if r else 0

    def mark_read(self, notif_id: str, user_id: int) -> bool:
        with self._conn() as c:
            cur = c.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notif_id, user_id))
            return cur.rowcount > 0

    def mark_all_read(self, user_id: int) -> int:
        with self._conn() as c:
            cur = c.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user_id,))
            return cur.rowcount

    def get_prefs(self, user_id: int) -> Dict[str, Any]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM notification_prefs WHERE user_id=?", (user_id,)).fetchone()
        if not r:
            return dict(user_id=user_id, radius_m=3000, min_risk_level="Watch",
                        in_app_enabled=True, push_enabled=False, fcm_token=None,
                        share_anonymized_alerts=True, updated_at=_now_iso())
        d = dict(r)
        d["in_app_enabled"] = bool(d["in_app_enabled"])
        d["push_enabled"] = bool(d["push_enabled"])
        d["share_anonymized_alerts"] = bool(d["share_anonymized_alerts"])
        return d

    def save_prefs(self, user_id: int, prefs: Dict[str, Any]) -> Dict[str, Any]:
        now = _now_iso()
        cur = self.get_prefs(user_id)
        merged = {
            "radius_m": int(prefs.get("radius_m", cur["radius_m"])),
            "min_risk_level": prefs.get("min_risk_level", cur["min_risk_level"]),
            "in_app_enabled": 1 if prefs.get("in_app_enabled", cur["in_app_enabled"]) else 0,
            "push_enabled": 1 if prefs.get("push_enabled", cur["push_enabled"]) else 0,
            "fcm_token": prefs.get("fcm_token", cur["fcm_token"]),
            "share_anonymized_alerts": 1 if prefs.get("share_anonymized_alerts", cur["share_anonymized_alerts"]) else 0,
        }
        with self._conn() as c:
            c.execute(
                """INSERT INTO notification_prefs
                   (user_id, radius_m, min_risk_level, in_app_enabled, push_enabled, fcm_token,
                    share_anonymized_alerts, updated_at)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     radius_m=excluded.radius_m,
                     min_risk_level=excluded.min_risk_level,
                     in_app_enabled=excluded.in_app_enabled,
                     push_enabled=excluded.push_enabled,
                     fcm_token=excluded.fcm_token,
                     share_anonymized_alerts=excluded.share_anonymized_alerts,
                     updated_at=excluded.updated_at""",
                (user_id, merged["radius_m"], merged["min_risk_level"], merged["in_app_enabled"],
                 merged["push_enabled"], merged["fcm_token"], merged["share_anonymized_alerts"], now)
            )
        return self.get_prefs(user_id)


_DEFAULT_DB: Optional[SatelliteDB] = None


def get_db() -> SatelliteDB:
    global _DEFAULT_DB
    if _DEFAULT_DB is None:
        _DEFAULT_DB = SatelliteDB()
    return _DEFAULT_DB
