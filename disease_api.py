"""FastAPI routes for Real AI Crop Disease Detection, Treatments, Shopping, and Follow-ups."""
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import disease
from .auth import current_user
from .config import CROPS
from .disease_db import get_disease_db
from .disease_kb import DISEASE_KB, get_crop_questions, get_disease_record

router = APIRouter(prefix="/api/disease", tags=["disease"])
_SEEDED = False


def _ensure_seeded():
    global _SEEDED
    db = get_disease_db()
    if not _SEEDED:
        db.seed_kb(DISEASE_KB)
        _SEEDED = True
    return db


class PredictIn(BaseModel):
    crop: str
    image_b64: str
    answers: Optional[Dict[str, str]] = None
    farm_id: Optional[str] = None


class FollowupIn(BaseModel):
    prediction_id: str
    status: str = Field(..., min_length=2, max_length=60)
    notes: str = Field("", max_length=500)


@router.get("/status")
def disease_model_status():
    _ensure_seeded()
    return disease.model_status()


@router.get("/questions/{crop}")
def disease_questions(crop: str):
    if crop not in CROPS:
        raise HTTPException(404, detail=dict(message="Unknown crop.", code="invalid_crop"))
    return {"crop": crop, "questions": get_crop_questions(crop)}


@router.get("/info/{crop}/{disease_key}")
def disease_info(crop: str, disease_key: str):
    _ensure_seeded()
    rec = get_disease_record(crop, disease_key)
    if not rec:
        raise HTTPException(404, detail=dict(message="No verified disease record found for this crop-disease pair.", code="not_found"))
    return rec


@router.post("/predict")
def predict_disease(inp: PredictIn, request: Request):
    if inp.crop not in CROPS:
        raise HTTPException(400, detail=dict(message="Unknown crop.", code="invalid_crop"))
    db = _ensure_seeded()
    user = current_user(request)
    uid = user["id"] if user else None

    try:
        img = disease.decode_image(inp.image_b64)
        sha = disease.image_sha256(inp.image_b64)
    except Exception:
        raise HTTPException(400, detail=dict(message="Invalid image data.", code="bad_image"))

    res = disease.analyze(img, inp.crop, answers=inp.answers)
    pred_id = db.record_prediction(uid, inp.farm_id, inp.crop, sha, img.width, img.height, res)

    # Optional Satellite Early Warning integration
    satellite_context = None
    if inp.farm_id and uid is not None:
        try:
            from .satellite.db import get_db as get_sat_db
            sdb = get_sat_db()
            farm = sdb.get_farm(inp.farm_id)
            if farm and farm["user_id"] == uid:
                anom = sdb.get_latest_anomaly(inp.farm_id)
                zones = sdb.get_zones(inp.farm_id)
                satellite_context = {
                    "farm_name": farm["name"],
                    "satellite_severity": anom["severity"] if anom else "Normal",
                    "ndvi_drop": anom["ndvi_drop"] if anom else 0.0,
                    "acquisition_date": anom.get("detected_at", "")[:10] if anom else None,
                    "stressed_zones": [z["zone_name"] for z in zones if z["warning_level"] != "Healthy"],
                    "note": "Satellite stress alone does not confirm disease; combined with leaf AI assessment.",
                }
        except Exception:
            satellite_context = None

    return {
        "prediction_id": pred_id,
        "crop": inp.crop,
        "crop_name": CROPS[inp.crop]["name"]["en"],
        "source": res.get("source", "symptom_check"),
        "confidence": res.get("confidence"),
        "diagnosis_list": res.get("diagnosis_list", []),
        "kb_entry": res.get("kb_entry"),
        "questions": res.get("questions", []),
        "result": res,
        "satellite_context": satellite_context,
    }


@router.get("/history")
def prediction_history(request: Request):
    db = _ensure_seeded()
    user = current_user(request)
    uid = user["id"] if user else None
    return {"predictions": db.list_predictions(uid, limit=25)}


@router.post("/followup")
def add_followup(inp: FollowupIn, request: Request):
    db = _ensure_seeded()
    user = current_user(request)
    uid = user["id"] if user else None
    return db.add_followup(inp.prediction_id, uid, inp.status.strip(), inp.notes.strip())
