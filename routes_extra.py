"""API routes for the dashboard sections (weather, market intelligence, profit calculator, assistant,
marketplace, farm report). Thin wrappers over the modules; errors become clean JSON messages."""
import logging
import os
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel

from . import assistant, farmreport, intel, marketplace, profitcalc
from .config import CITIES, CROPS
from .soil.reference import DISTRICTS
from .weather import get_weather

log = logging.getLogger("agrogenius.extra")
router = APIRouter(prefix="/api", tags=["dashboard"])


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, detail=dict(message=str(e), code="invalid_input"))
    except KeyError as e:
        raise HTTPException(404, detail=dict(message=str(e).strip("'\""), code="not_found"))
    except PermissionError as e:
        raise HTTPException(403, detail=dict(message=str(e), code="forbidden"))
    except Exception:
        log.exception("route error")
        raise HTTPException(500, detail=dict(message="Something went wrong. Please try again.", code="server_error"))


class ImportIn(BaseModel):
    crop: str
    csv_text: str


class ProfitIn(BaseModel):
    area: float = 1.0
    costs_per_acre: dict = {}
    yield_per_acre: float = 0.0
    price_per_q: float = 0.0
    other_income: float = 0.0
    loan_amount: float = 0.0
    loan_rate: float = 0.0
    loan_months: float = 0.0


class AssistIn(BaseModel):
    message: str
    lang: str = "en"
    district: str = "Davanagere"
    crop: Optional[str] = None
    area: float = 2.0


class ListingIn(BaseModel):
    kind: str = ""
    crop: str = ""
    quantity_q: float = 0.0
    price_per_q: float = 0.0
    district: str = ""
    village: str = ""
    notes: str = ""
    display_name: str = ""


class InquiryIn(BaseModel):
    name: str = ""
    phone: str = ""
    message: str = ""


class ReportIn(BaseModel):
    analysis: dict
    farm: dict = {}


@router.get("/locations")
def locations():
    return dict(districts=sorted(DISTRICTS), crops={k: v["name"] for k, v in CROPS.items()})


@router.get("/crop-stages/{crop}")
def crop_stages(crop: str, sowing_date: Optional[str] = None):
    from .crop_stages import get_crop_stage_info
    return get_crop_stage_info(crop, sowing_date=sowing_date)


@router.get("/weather/{district}")
def weather(district: str):
    if district not in CITIES:
        raise HTTPException(404, detail=dict(message="Unknown location.", code="not_found"))
    w = _guard(get_weather, district)
    return dict(district=district, **{k: w[k] for k in ("source", "days", "alerts", "spray", "summary")})


@router.get("/intel/overview")
def intel_overview():
    return _guard(intel.overview)


@router.get("/intel/{crop}")
def intel_crop(crop: str):
    if crop not in CROPS:
        raise HTTPException(404, detail=dict(message="Unknown crop.", code="not_found"))
    return _guard(intel.crop_detail, crop)


@router.post("/intel/import")
def intel_import(inp: ImportIn):
    if os.environ.get("ALLOW_PRICE_IMPORT", "1") != "1":
        raise HTTPException(403, detail=dict(message="Price import is disabled on this server.", code="forbidden"))
    return _guard(intel.import_csv, inp.crop, inp.csv_text)


@router.get("/profit/defaults")
def profit_defaults(crop: str, district: str, area: float = 1.0, irrigated: int = 1):
    return _guard(profitcalc.defaults, crop, district, area, irrigated)


@router.post("/profit/calc")
def profit_calc(inp: ProfitIn):
    return _guard(profitcalc.calculate, (inp.model_dump() if hasattr(inp, "model_dump") else inp.dict()))


@router.post("/assistant")
def assist(inp: AssistIn):
    return _guard(assistant.reply, inp.message, inp.lang, inp.district, inp.crop, inp.area)


@router.get("/mkt/listings")
def mkt_list(kind: str = "", crop: str = "", district: str = ""):
    return dict(listings=_guard(marketplace.list_listings, kind or None, crop or None, district or None))


@router.post("/mkt/listings")
def mkt_create(inp: ListingIn):
    return _guard(marketplace.create, (inp.model_dump() if hasattr(inp, "model_dump") else inp.dict()))


@router.post("/mkt/listings/{lid}/inquire")
def mkt_inquire(lid: str, inp: InquiryIn):
    return _guard(marketplace.inquire, lid, (inp.model_dump() if hasattr(inp, "model_dump") else inp.dict()))


@router.get("/mkt/listings/{lid}/inquiries")
def mkt_inquiries(lid: str, token: str = Header(None, alias="X-Owner-Token")):
    return _guard(marketplace.inquiries, lid, token)


@router.delete("/mkt/listings/{lid}")
def mkt_delete(lid: str, token: str = Header(None, alias="X-Owner-Token")):
    return _guard(marketplace.delete, lid, token)


@router.post("/farmreport")
def farm_report(inp: ReportIn):
    pdf = _guard(farmreport.build_pdf, inp.analysis, inp.farm)
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="AgroGenius_Farm_Report.pdf"', "Cache-Control": "no-store"})
