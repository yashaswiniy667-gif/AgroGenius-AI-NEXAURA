"""FastAPI routes for the Soil Lab Report Analyzer (thin wrapper over service.py).
The per-report secret travels in the X-Report-Token header (never in the URL)."""
import logging
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel

from . import service
from .extract import ReportError

log = logging.getLogger("agrogenius.soil")
router = APIRouter(prefix="/api/soil", tags=["soil"])
NOSTORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class UploadIn(BaseModel):
    filename: str
    content_b64: str


class AnalyzeIn(BaseModel):
    values: dict


class ClimateIn(BaseModel):
    state: str
    district: str
    season: str


class RecommendIn(BaseModel):
    state: str = ""
    district: str = ""
    taluk: str = ""
    village: str = ""
    area_acres: float = 1.0
    irrigation: str = ""
    season: str = ""
    soil_type: Optional[str] = None
    climate: Optional[dict] = None


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ReportError as e:
        raise HTTPException(400, detail=dict(message=str(e), code=e.code))
    except ValueError as e:
        raise HTTPException(400, detail=dict(message=str(e), code="invalid_input"))
    except service.NotFound as e:
        raise HTTPException(404, detail=dict(message=str(e), code="not_found"))
    except service.Forbidden as e:
        raise HTTPException(403, detail=dict(message=str(e), code="forbidden"))
    except HTTPException:
        raise
    except Exception:
        log.exception("soil analyzer error")
        raise HTTPException(500, detail=dict(message="Something went wrong while processing. Please try again or enter values manually.", code="server_error"))


@router.get("/meta")
def meta():
    return service.meta()


@router.post("/upload")
def upload(inp: UploadIn):
    return _guard(service.upload, inp.filename, inp.content_b64)


@router.post("/manual")
def manual():
    return _guard(service.start_manual)


@router.post("/climate")
def climate(inp: ClimateIn):
    return _guard(service.climate, inp.state, inp.district, inp.season)


@router.post("/{rid}/analyze")
def analyze(rid: str, inp: AnalyzeIn, token: str = Header(None, alias="X-Report-Token")):
    return _guard(service.analyze, rid, token, inp.values)


@router.post("/{rid}/recommend")
def recommend(rid: str, inp: RecommendIn, token: str = Header(None, alias="X-Report-Token")):
    return _guard(service.recommend_crops, rid, token, (inp.model_dump() if hasattr(inp, "model_dump") else inp.dict()))


@router.get("/{rid}/original")
def original(rid: str, token: str = Header(None, alias="X-Report-Token")):
    data, mime, name = _guard(service.original, rid, token)
    return Response(content=data, media_type=mime, headers=dict(NOSTORE, **{"Content-Disposition": f'inline; filename="{name}"'}))


@router.get("/{rid}/report.pdf")
def report(rid: str, token: str = Header(None, alias="X-Report-Token")):
    pdf = _guard(service.report_pdf, rid, token)
    return Response(content=pdf, media_type="application/pdf", headers=dict(NOSTORE, **{"Content-Disposition": 'attachment; filename="AgroGenius_Soil_Report.pdf"'}))


@router.delete("/{rid}")
def delete(rid: str, token: str = Header(None, alias="X-Report-Token")):
    return dict(deleted=_guard(service.delete, rid, token))
