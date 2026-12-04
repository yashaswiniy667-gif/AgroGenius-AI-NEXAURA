"""FastAPI routes for nearest Krishi Vigyan Kendra (KVK) lookup and privacy-safe action logging."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import current_user
from .kvk import cached_find_nearest_kvks, log_kvk_action

router = APIRouter(prefix="/api/kvk", tags=["kvk"])


class KvkActionIn(BaseModel):
    kvk_id: str = Field(..., min_length=1, max_length=80)
    action: str = Field(..., min_length=2, max_length=32)


@router.get("/nearest")
def nearest_kvk(
    request: Request,
    field_id: Optional[str] = None,
    district: Optional[str] = None,
    state: Optional[str] = None,
):
    user = current_user(request)
    if not user:
        raise HTTPException(401, detail=dict(message="Authentication required.", code="auth_required"))

    lat: Optional[float] = None
    lon: Optional[float] = None
    used_district = (district or "").strip() or None
    used_state = (state or "").strip() or None

    if field_id:
        from .satellite.db import get_db as get_sat_db
        farm = get_sat_db().get_farm(field_id)
        if not farm:
            raise HTTPException(404, detail=dict(message="Field not found.", code="not_found"))
        if farm["user_id"] != user["id"]:
            raise HTTPException(403, detail=dict(message="Access denied for this field.", code="forbidden"))
        used_district = farm.get("district") or used_district
        used_state = farm.get("state") or used_state
        lat = farm.get("centroid_lat")
        lon = farm.get("centroid_lon")

    missing_district = not used_district and (lat is None or lon is None)
    res = cached_find_nearest_kvks(
        user_id=user["id"],
        field_id=field_id or "",
        district=used_district,
        state=used_state or "Karnataka",
        lat=lat,
        lon=lon,
    )
    res["missing_district"] = missing_district
    res["district"] = used_district or ""
    return res


@router.post("/action")
def record_kvk_action(inp: KvkActionIn):
    log_kvk_action(inp.kvk_id, inp.action)
    return {"ok": True}
