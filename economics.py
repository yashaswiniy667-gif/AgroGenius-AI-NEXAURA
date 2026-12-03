"""Yield, cost, revenue and profit estimates per crop (uses the existing yield + price models)."""
from datetime import date, timedelta

from .. import profit as profit_mod
from ..config import CROPS
from ..models import HORIZON, price_forecast
from .reference import EC_YIELD_LOSS_PER_DS, SEASONS, SOIL_PROFILE
from .suitability import residual_moisture

PRICE_SOURCE_NOTE = "Prices: forecast when harvest is within 30 weeks, otherwise the crop's indicative reference price"


def n_index(n_kg_ha):
    """Map available N (kg/ha) onto the 0-1 soil-N index of the yield model (low/medium/high = 280/560 kg/ha)."""
    if n_kg_ha is None:
        return 0.5
    if n_kg_ha <= 280: return 0.05 + 0.30 * n_kg_ha / 280
    if n_kg_ha <= 560: return 0.35 + 0.35 * (n_kg_ha - 280) / 280
    return 0.70 + 0.25 * min(1.0, (n_kg_ha - 560) / 560)


def weeks_to_harvest(crop, season, today=None):
    today = today or date.today()
    m, d = SEASONS[season]["start"]
    start = date(today.year, m, d)
    if start < today - timedelta(days=45):
        start = date(today.year + 1, m, d)
    wait = max(0, (start - today).days // 7)
    return wait + CROPS[crop]["duration_weeks"], wait


def estimate(crop, vals, climate, irrigated, season, area, ph_default=6.8, soil_type=None):
    c = CROPS[crop]
    hw, wait = weeks_to_harvest(crop, season)
    ec = vals.get("ec")
    limit = SOIL_PROFILE[crop]["ec_limit"]
    yf = 1.0
    if ec is not None and ec > limit:
        yf = max(0.5, 1 - EC_YIELD_LOSS_PER_DS * (ec - limit))
    soil_ph = vals.get("ph", ph_default)
    if residual_moisture(crop, soil_type, season):   # stored monsoon moisture stands in for in-season rain (assumption)
        climate = dict(climate, rain=max(climate["rain"], 0.85 * c["rain_opt"][0]))
    sim = profit_mod.simulate(crop, None, area, n_index(vals.get("n")), soil_ph, irrigated, 0.0, 0.0,
                              weeks_to_harvest=min(hw, HORIZON), climate=climate, yield_factor=yf, n=2000)
    if hw <= HORIZON:
        price = price_forecast(crop)["mid"][hw]
        price_src = "forecast"
    else:
        price = c["base_price"]
        price_src = "indicative reference price"
        # price uncertainty: replace the forecast price used inside simulate with reference price
        ratio = price / sim["price_at_harvest"]
        sim = {**sim, "p10": (sim["p10"] + sim["cost"]) * ratio - sim["cost"],
               "p50": (sim["p50"] + sim["cost"]) * ratio - sim["cost"], "p90": (sim["p90"] + sim["cost"]) * ratio - sim["cost"]}
    cost = area * c["cost"]
    revenue = area * sim["yield_p50"] * price
    return dict(yield_p10=sim["yield_p10"], yield_p50=sim["yield_p50"], yield_p90=sim["yield_p90"], price=price, price_source=price_src,
                cost=cost, revenue=revenue, profit=revenue - cost, profit_p10=sim["p10"], profit_p50=sim["p50"], profit_p90=sim["p90"],
                harvest_weeks=hw, wait_weeks=wait, salinity_yield_factor=yf)
