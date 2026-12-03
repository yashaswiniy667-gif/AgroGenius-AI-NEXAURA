"""AgroGenius AI - FastAPI backend.   Run:  uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import advice, disease, models, profit
from .config import CITIES, CROPS, LANGS, STATIC_DIR
from .weather import get_weather



@asynccontextmanager
async def lifespan(_app):
    models.get_bundle()  # trains once (~10 s), then cached in models/bundle.joblib
    try:                 # Soil Analyzer warm-up must never stop the original features from starting
        from .soil import ml as soil_ml, storage as soil_storage
        soil_ml.get_model()
        soil_storage.get_store().purge_older_than(int(__import__("os").environ.get("SOIL_RETENTION_DAYS", "30")))
    except Exception as exc:  # pragma: no cover
        print("Soil analyzer warm-up skipped:", exc)
    yield


app = FastAPI(title="AgroGenius AI", version="1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class FarmInput(BaseModel):
    crop: str
    city: str = "Davangere"
    area_acres: float = Field(1.0, gt=0, le=1000)
    soil_n: float = Field(0.5, ge=0, le=1)       # soil nitrogen index 0 (low) .. 1 (high)
    soil_ph: float = Field(6.5, ge=3.5, le=9.5)
    irrigated: bool = True
    weeks_to_harvest: Optional[int] = Field(None, ge=1, le=30)
    lang: str = "en"
    image_b64: Optional[str] = None


def _check(inp):
    if inp.crop not in CROPS:
        raise HTTPException(400, "unknown crop")
    if inp.city not in CITIES:
        raise HTTPException(400, "unknown city")
    if inp.lang not in LANGS:
        inp.lang = "en"


try:  # new feature: AI Soil Lab Report Analyzer (isolated; failure here does not affect the rest)
    from .soil.api import router as soil_router
    app.include_router(soil_router)
except Exception as exc:  # pragma: no cover
    print("Soil analyzer routes unavailable:", exc)


try:  # dashboard sections: weather, market intelligence, profit calculator, assistant, marketplace, farm report
    from .routes_extra import router as extra_router
    app.include_router(extra_router)
except Exception as exc:  # pragma: no cover
    print("Dashboard routes unavailable:", exc)


try:  # accounts: register / login / logout / me
    from .auth import router as auth_router, current_user
    app.include_router(auth_router)
except Exception as exc:  # pragma: no cover
    print("Auth routes unavailable:", exc)
    current_user = None


@app.get("/")
def welcome():
    return FileResponse(STATIC_DIR / "welcome.html")


@app.get("/login")
def login_page(request: Request):
    if current_user and current_user(request):
        return RedirectResponse("/app")
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/app")
def dashboard(request: Request):
    if current_user and not current_user(request):
        return RedirectResponse("/login")
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/meta")
def meta():
    return dict(
        crops={k: v["name"] for k, v in CROPS.items()},
        cities=list(CITIES),
        districts=sorted(__import__("app.soil.reference", fromlist=["DISTRICTS"]).DISTRICTS),
        langs=LANGS,
        note="Training data is synthetic; see README.")


@app.get("/api/prices/{crop}")
def prices(crop: str):
    if crop not in CROPS:
        raise HTTPException(404, "unknown crop")
    return models.price_forecast(crop)


@app.post("/api/analyze")
def analyze(inp: FarmInput):
    _check(inp)
    lang, c = inp.lang, CROPS[inp.crop]

    # 1) disease (optional image)
    dis = None
    sev = 0.0
    if inp.image_b64:
        try:
            dis = disease.analyze(disease.decode_image(inp.image_b64), inp.crop)
        except Exception:
            dis = dict(error="bad_image")
        if "error" not in dis:
            sev = dis["severity"]
            info = advice.DISEASE[dis["key"]]
            dis["name"] = info["name"][lang]
            dis["action"] = info["action"][lang]

    # 2) weather + risk (+ explainable drivers)
    wx = get_weather(inp.city)
    risk_p, drivers = models.predict_risk(inp.crop, wx["features"], sev, inp.irrigated)

    # 3) profit with / without treatment, and sell timing
    hw = inp.weeks_to_harvest or c["duration_weeks"]
    args = (inp.crop, inp.city, inp.area_acres, inp.soil_n, inp.soil_ph, inp.irrigated, sev, risk_p)
    base = profit.simulate(*args, treat=False, weeks_to_harvest=hw)
    treat = profit.simulate(*args, treat=True, weeks_to_harvest=hw)
    treat_better = sev >= 0.05 and treat["p50"] > base["p50"]
    chosen = treat if treat_better else base
    sell = profit.sell_advice(inp.crop, hw)

    t = advice.T[lang]
    return dict(
        crop=inp.crop, crop_name=c["name"][lang],
        disease=dis, weather=wx,
        risk=dict(probability=risk_p, level=advice.risk_level(risk_p),
                  level_text=advice.RISK[lang][advice.risk_level(risk_p)], drivers=drivers),
        yield_forecast=dict(p10=base["yield_p10"], p50=base["yield_p50"], p90=base["yield_p90"], unit="quintal/acre"),
        profit=dict(no_treatment=base, with_treatment=treat, recommended=chosen,
                    treat_recommended=treat_better,
                    treat_text=(t["treat_yes"] if treat_better else t["treat_no"]) if sev >= 0.05 else None),
        price=models.price_forecast(inp.crop),
        sell=dict(sell, text=advice.sell_text(lang, sell)),
        summary=advice.build_summary(lang, c["name"][lang], risk_p, chosen["p50"], sell),
        disclaimer="Decision-support estimate from a prototype model; verify with your local agriculture officer.")


@app.post("/api/recommend")
def recommend(inp: FarmInput):
    _check(inp)
    rows = profit.recommend(inp.city, inp.area_acres, inp.soil_n, inp.soil_ph, inp.irrigated)
    for r in rows:
        r["name"] = CROPS[r["crop"]]["name"][inp.lang]
    return dict(rows=rows)
