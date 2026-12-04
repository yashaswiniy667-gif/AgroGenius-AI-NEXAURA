"""SQLite storage for Disease Detection, Treatment KB, Uploads, Predictions, and Follow-ups."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import DATA_DIR


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DiseaseDB:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path or (DATA_DIR / "disease.db"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _init_schema(self) -> None:
        with self._conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS model_versions (
                    id TEXT PRIMARY KEY,
                    architecture TEXT NOT NULL,
                    confidence_threshold REAL NOT NULL,
                    metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS disease_classes (
                    class_label TEXT PRIMARY KEY,
                    crop TEXT NOT NULL,
                    disease_key TEXT NOT NULL,
                    display_name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS diseases (
                    id TEXT PRIMARY KEY,
                    crop TEXT NOT NULL,
                    disease_key TEXT NOT NULL,
                    disease_name TEXT NOT NULL,
                    scientific_name TEXT,
                    info_json TEXT NOT NULL,
                    sources TEXT NOT NULL,
                    last_verified TEXT NOT NULL,
                    UNIQUE(crop, disease_key)
                );

                CREATE TABLE IF NOT EXISTS treatments (
                    id TEXT PRIMARY KEY,
                    crop TEXT NOT NULL,
                    disease_key TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    active_ingredient TEXT NOT NULL,
                    formulation TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    UNIQUE(crop, disease_key, product_name)
                );

                CREATE TABLE IF NOT EXISTS medicine_products (
                    id TEXT PRIMARY KEY,
                    treatment_id TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    active_ingredient TEXT NOT NULL,
                    manufacturer TEXT NOT NULL,
                    formulation TEXT NOT NULL,
                    pack_size TEXT NOT NULL,
                    price_note TEXT NOT NULL,
                    FOREIGN KEY(treatment_id) REFERENCES treatments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS retailer_links (
                    id TEXT PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    seller_name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    availability TEXT NOT NULL,
                    FOREIGN KEY(product_id) REFERENCES medicine_products(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS image_uploads (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER,
                    farm_id TEXT,
                    crop TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS predictions (
                    id TEXT PRIMARY KEY,
                    upload_id TEXT NOT NULL,
                    user_id INTEGER,
                    farm_id TEXT,
                    crop TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    disease_key TEXT,
                    label TEXT,
                    confidence REAL,
                    model_version TEXT,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(upload_id) REFERENCES image_uploads(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS treatment_history (
                    id TEXT PRIMARY KEY,
                    prediction_id TEXT NOT NULL,
                    user_id INTEGER,
                    product_name TEXT NOT NULL,
                    applied_date TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(prediction_id) REFERENCES predictions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS followup_records (
                    id TEXT PRIMARY KEY,
                    prediction_id TEXT NOT NULL,
                    user_id INTEGER,
                    status TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(prediction_id) REFERENCES predictions(id) ON DELETE CASCADE
                );
            """)

    def seed_kb(self, diseases_data: Dict[tuple, Dict[str, Any]]) -> None:
        with self._conn() as c:
            for (crop, dkey), rec in diseases_data.items():
                did = f"{crop}_{dkey}"
                c.execute(
                    """INSERT INTO diseases(id, crop, disease_key, disease_name, scientific_name, info_json, sources, last_verified)
                       VALUES(?,?,?,?,?,?,?,?)
                       ON CONFLICT(crop, disease_key) DO UPDATE SET
                         disease_name=excluded.disease_name,
                         scientific_name=excluded.scientific_name,
                         info_json=excluded.info_json,
                         sources=excluded.sources,
                         last_verified=excluded.last_verified""",
                    (did, crop, dkey, rec["disease_name"], rec.get("scientific_name"),
                     json.dumps(rec), rec["sources"], rec["last_verified"])
                )
                for t in rec.get("treatments", []):
                    tid = f"{did}_{t['active_ingredient'][:24]}".replace(" ", "_")
                    c.execute(
                        """INSERT INTO treatments(id, crop, disease_key, product_name, active_ingredient, formulation, details_json, source_ref)
                           VALUES(?,?,?,?,?,?,?,?)
                           ON CONFLICT(crop, disease_key, product_name) DO UPDATE SET
                             active_ingredient=excluded.active_ingredient,
                             formulation=excluded.formulation,
                             details_json=excluded.details_json,
                             source_ref=excluded.source_ref""",
                        (tid, crop, dkey, t["product_name"], t["active_ingredient"],
                         t["formulation"], json.dumps(t), t["source_ref"])
                    )
                    pid = f"prod_{tid}"
                    c.execute(
                        """INSERT OR REPLACE INTO medicine_products
                           (id, treatment_id, product_name, active_ingredient, manufacturer, formulation, pack_size, price_note)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (pid, tid, t["product_name"], t["active_ingredient"], t["manufacturer"],
                         t["formulation"], t["pack_size"], t["price_note"])
                    )
                    c.execute("DELETE FROM retailer_links WHERE product_id=?", (pid,))
                    for rl in t.get("retailers", []):
                        c.execute(
                            "INSERT INTO retailer_links(id, product_id, seller_name, url, availability) VALUES(?,?,?,?,?)",
                            (uuid.uuid4().hex[:12], pid, rl["seller_name"], rl["url"], rl["availability"])
                        )

    def record_prediction(
        self,
        user_id: Optional[int],
        farm_id: Optional[str],
        crop: str,
        sha256: str,
        width: int,
        height: int,
        res: Dict[str, Any],
    ) -> str:
        uid = uuid.uuid4().hex[:16]
        pid = uuid.uuid4().hex[:16]
        now = _now()
        with self._conn() as c:
            c.execute(
                "INSERT INTO image_uploads(id, user_id, farm_id, crop, sha256, width, height, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (uid, user_id, farm_id, crop, sha256, width, height, now)
            )
            c.execute(
                """INSERT INTO predictions
                   (id, upload_id, user_id, farm_id, crop, mode, disease_key, label, confidence, model_version, result_json, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pid, uid, user_id, farm_id, crop, res.get("mode", "unknown"),
                 res.get("key"), res.get("label"), res.get("confidence"),
                 res.get("model_version"), json.dumps(res), now)
            )
        return pid

    def list_predictions(self, user_id: Optional[int] = None, limit: int = 25) -> List[Dict[str, Any]]:
        with self._conn() as c:
            if user_id is not None:
                rows = c.execute(
                    "SELECT * FROM predictions WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                    (user_id, limit)
                ).fetchall()
            else:
                rows = c.execute("SELECT * FROM predictions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def add_followup(self, prediction_id: str, user_id: Optional[int], status: str, notes: str = "") -> Dict[str, Any]:
        fid = uuid.uuid4().hex[:16]
        now = _now()
        with self._conn() as c:
            c.execute(
                "INSERT INTO followup_records(id, prediction_id, user_id, status, notes, created_at) VALUES(?,?,?,?,?,?)",
                (fid, prediction_id, user_id, status, notes, now)
            )
        return {"id": fid, "prediction_id": prediction_id, "status": status, "notes": notes, "created_at": now}


_DB: Optional[DiseaseDB] = None


def get_disease_db() -> DiseaseDB:
    global _DB
    if _DB is None:
        _DB = DiseaseDB()
    return _DB
