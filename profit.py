"""Profit Pilot: Monte-Carlo profit simulation that fuses disease, weather risk,
yield forecast and price forecast into ONE decision (the core of AgroGenius AI)."""
import numpy as np

from .config import CROPS
from .models import HORIZON, predict_risk, predict_yield, predict_yield_climate, price_forecast
from .weather import get_weather

Z90 = 2.563  # width of P10..P90 in sigmas
DISEASE_LOSS_UNTREATED = 0.70   # yield lost at severity=1 without treatment (assumption)
DISEASE_LOSS_TREATED = 0.25     # ... with timely treatment (assumption)


def _sigma(lo, hi):
    return max(0.03, (np.log(max(hi, 1e-6)) - np.log(max(lo, 1e-6))) / Z90)


def simulate(crop, city, area, soil_n, soil_ph, irrigated, sev, risk_p,
             treat=False, weeks_to_harvest=None, n=3000, seed=42, climate=None, yield_factor=1.0):
    c = CROPS[crop]
    rng = np.random.default_rng(seed)
    hw = int(min(HORIZON, max(1, weeks_to_harvest or c["duration_weeks"])))
    if climate:  # explicit seasonal climate (Soil Analyzer); otherwise city normals (Farm Advisor)
        y10, y50, y90 = predict_yield_climate(crop, climate["temp"], climate["rain"], climate["rh"],
                                              soil_n, soil_ph, irrigated)
    else:
        y10, y50, y90 = predict_yield(crop, city, soil_n, soil_ph, irrigated)
    y10, y50, y90 = y10 * yield_factor, y50 * yield_factor, y90 * yield_factor
    pf = price_forecast(crop)

    yld = y50 * np.exp(_sigma(y10, y90) * rng.standard_normal(n))
    occurs = rng.random(n) < risk_p
    yld = yld * (1 - occurs * rng.uniform(0.15, 0.5, n))
    yld = yld * (1 - (DISEASE_LOSS_TREATED if treat else DISEASE_LOSS_UNTREATED) * sev)

    price = pf["mid"][hw] * np.exp(_sigma(pf["lo"][hw], pf["hi"][hw]) * rng.standard_normal(n))
    cost = area * c["cost"] + (area * c["treat_cost"] if treat and sev > 0 else 0)
    profit = area * yld * price - cost
    p10, p50, p90 = np.percentile(profit, [10, 50, 90])
    return dict(p10=float(p10), p50=float(p50), p90=float(p90), prob_loss=float((profit < 0).mean()),
                yield_p10=y10, yield_p50=y50, yield_p90=y90, price_at_harvest=pf["mid"][hw],
                harvest_week=hw, cost=float(cost))


def sell_advice(crop, harvest_week):
    c, pf = CROPS[crop], price_forecast(crop)
    h = int(min(HORIZON, harvest_week))
    last = min(HORIZON, h + c["max_hold"])
    net = [pf["mid"][w] * (1 - c["storage_loss"] * (w - h)) for w in range(h, last + 1)]
    best = int(np.argmax(net))
    gain = net[best] - pf["mid"][h]
    if best > 0 and gain / pf["mid"][h] >= 0.03:
        return dict(action="hold", wait_weeks=best, gain_per_quintal=float(gain),
                    harvest_price=pf["mid"][h], best_price=net[best], best_week=h + best)
    return dict(action="sell", wait_weeks=0, gain_per_quintal=0.0, harvest_price=pf["mid"][h],
                best_price=pf["mid"][h], best_week=h)


def recommend(city, area, soil_n, soil_ph, irrigated):
    wx = get_weather(city)["features"]
    rows = []
    for crop in CROPS:
        rp, _ = predict_risk(crop, wx, 0.0, irrigated)
        s = simulate(crop, city, area, soil_n, soil_ph, irrigated, 0.0, rp, n=1500)
        score = s["p50"] - 0.5 * (s["p50"] - s["p10"])  # risk-adjusted
        rows.append(dict(crop=crop, risk=rp, p10=s["p10"], p50=s["p50"], p90=s["p90"],
                         prob_loss=s["prob_loss"], score=float(score)))
    rows.sort(key=lambda r: -r["score"])
    return rows
