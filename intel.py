"""Market Intelligence: price trends, forecasts, sell timing, and real-price CSV import."""
import io
import re

import numpy as np
import pandas as pd

from . import models, profit
from .config import CROPS, DATA_DIR


def _trend(pct):
    return "up" if pct >= 3 else ("down" if pct <= -3 else "flat")


def crop_detail(crop):
    pf = models.price_forecast(crop)
    c = CROPS[crop]
    hist = np.array(pf["hist"])
    now = float(hist[-1])
    pct = lambda a, b: round((a / b - 1) * 100, 1) if b else 0.0
    rank = float((hist <= now).mean() * 100)
    sell = profit.sell_advice(crop, c["duration_weeks"])
    wk4 = float(hist[-5]) if len(hist) >= 5 else now
    fc4, fc12 = pf["mid"][min(4, len(pf["mid"]) - 1)], pf["mid"][min(12, len(pf["mid"]) - 1)]
    best_i = int(np.argmax(pf["mid"]))
    return dict(crop=crop, name=c["name"], source=pf["source"], unit="Rs per quintal",
                hist_dates=pf["hist_dates"], hist=pf["hist"], fc_dates=pf["fc_dates"], mid=pf["mid"], lo=pf["lo"], hi=pf["hi"],
                stats=dict(now=round(now), chg_4w_pct=pct(now, wk4), fc_4w_pct=pct(fc4, now), fc_12w_pct=pct(fc12, now),
                           high_52w=round(float(hist.max())), low_52w=round(float(hist.min())), avg_52w=round(float(hist.mean())),
                           percentile_52w=round(rank), best_week=best_i, best_price=round(pf["mid"][best_i]),
                           volatility="High" if c["price_vol"] >= 0.15 else ("Medium" if c["price_vol"] >= 0.08 else "Low")),
                sell=sell, msp_note="Check the official MSP for MSP crops (paddy, ragi, maize, jowar, tur, groundnut, sunflower, soybean, cotton, gram, moong).")


def overview():
    rows = []
    for crop, c in CROPS.items():
        pf = models.price_forecast(crop)
        now = pf["hist"][-1]
        wk4 = pf["hist"][-5] if len(pf["hist"]) >= 5 else now
        f4 = pf["mid"][4]
        chg4, fc4 = round((now / wk4 - 1) * 100, 1), round((f4 / now - 1) * 100, 1)
        rows.append(dict(crop=crop, name=c["name"], price=round(now), chg_4w_pct=chg4, fc_4w_pct=fc4, trend=_trend(fc4),
                         volatility="High" if c["price_vol"] >= 0.15 else ("Medium" if c["price_vol"] >= 0.08 else "Low"), source=pf["source"]))
    rows.sort(key=lambda r: -r["fc_4w_pct"])
    return dict(rows=rows, note="Prices are synthetic reference series unless a real mandi CSV was imported for that crop (source column).")


def import_csv(crop, csv_text):
    """Validate and store a real mandi-price CSV (columns: date, modal_price). Returns summary."""
    if crop not in CROPS:
        raise ValueError("Unknown crop.")
    if not csv_text or len(csv_text) > 2_000_000:
        raise ValueError("CSV is empty or larger than 2 MB.")
    try:
        df = pd.read_csv(io.StringIO(csv_text))
    except Exception:
        raise ValueError("Could not read the CSV. Use a header row with the columns: date,modal_price")
    cols = {re.sub(r"[^a-z]", "", c.lower()): c for c in df.columns}
    dcol = next((cols[k] for k in cols if k in ("date", "pricedate", "arrivaldate")), None)
    pcol = next((cols[k] for k in cols if k in ("modalprice", "modal", "price", "modalpricersquintal")), None)
    if not dcol or not pcol:
        raise ValueError("CSV needs a 'date' column and a 'modal_price' column (Rs per quintal).")
    df = df[[dcol, pcol]].copy()
    df.columns = ["date", "modal_price"]
    df["date"] = pd.to_datetime(df["date"], errors="coerce", dayfirst=True)
    df["modal_price"] = pd.to_numeric(df["modal_price"], errors="coerce")
    df = df.dropna()
    base = CROPS[crop]["base_price"]
    bad = df[(df["modal_price"] < base * 0.1) | (df["modal_price"] > base * 10)]
    df = df.drop(bad.index)
    if len(df) < 30:
        raise ValueError(f"Only {len(df)} usable rows - at least 30 dated price rows are needed (about 30 weeks or days of data).")
    span = (df["date"].max() - df["date"].min()).days
    if span < 150:
        raise ValueError("The data covers less than 5 months; provide at least a year for a seasonal forecast.")
    (DATA_DIR / "prices").mkdir(parents=True, exist_ok=True)
    df.sort_values("date").to_csv(DATA_DIR / "prices" / f"{crop}.csv", index=False)
    models._PRICE_CACHE.pop(crop, None)
    return dict(rows=int(len(df)), dropped_outliers=int(len(bad)), first=str(df["date"].min().date()), last=str(df["date"].max().date()),
                source="agmarknet_csv")
