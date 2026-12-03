"""14-day weather + farm alerts. Live from Open-Meteo (free, no key); falls back to a
climate-normal simulation when offline so the demo never breaks (source is always reported)."""
import json
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta

import numpy as np

from .config import CITIES

_CACHE = {}
TTL = 1800


def _features(tmax, tmin, rain, rh):
    return dict(
        heat_days=int(sum(1 for t in tmax if t > 36)),
        dry_days=int(sum(1 for r in rain if r < 1.0)),
        heavy_days=int(sum(1 for r in rain if r > 30)),
        humidity=float(np.mean(rh)),
        mean_temp=float(np.mean([(a + b) / 2 for a, b in zip(tmax, tmin)])),
        total_rain=float(sum(rain)),
    )


def _fetch_live(lat, lon, timeout=6):
    q = urllib.parse.urlencode(dict(
        latitude=lat, longitude=lon, timezone="auto", forecast_days=14,
        daily="temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max",
        hourly="relative_humidity_2m"))
    with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + q, timeout=timeout) as r:
        d = json.load(r)
    dl = d["daily"]
    tmax = [float(x) for x in dl["temperature_2m_max"]]
    tmin = [float(x) for x in dl["temperature_2m_min"]]
    rain = [float(x or 0) for x in dl["precipitation_sum"]]
    pop = [float(x or 0) for x in dl.get("precipitation_probability_max", [0] * len(tmax))]
    wind = [float(x or 0) for x in dl.get("wind_speed_10m_max", [0] * len(tmax))]
    hourly = [float(x) for x in d["hourly"]["relative_humidity_2m"] if x is not None]
    rh_day = [float(np.mean(hourly[i * 24:(i + 1) * 24])) if hourly[i * 24:(i + 1) * 24] else 60.0 for i in range(len(tmax))]
    return dl["time"], tmax, tmin, rain, pop, wind, rh_day, hourly


def _simulate(city):
    cl = CITIES[city]
    rng = np.random.default_rng(abs(sum(ord(c) for c in city)) + date.today().toordinal())
    n = 14
    tmax = (cl["temp"] + 5 + rng.normal(0, 2.0, n)).tolist()
    tmin = (cl["temp"] - 5 + rng.normal(0, 1.5, n)).tolist()
    daily_rain = cl["rain"] / 120.0  # ~120 days in a season
    wet = rng.random(n) < 0.35
    rain = [float(rng.exponential(daily_rain * 3)) if w else 0.0 for w in wet]
    pop = [float(np.clip(rng.normal(70 if w else 15, 12), 0, 100)) for w in wet]
    wind = np.clip(rng.normal(14, 5, n), 3, 45).tolist()
    rh_day = np.clip(cl["rh"] + rng.normal(0, 6, n), 25, 99).tolist()
    hourly = (cl["rh"] + rng.normal(0, 5, 24 * n)).tolist()
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(n)]
    return days, tmax, tmin, rain, pop, wind, rh_day, hourly


def _runs(flags):
    """Lengths and start indexes of consecutive True runs."""
    out, start = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append((start, i - start)); start = None
    return out


def make_alerts(days):
    """Indicative, crop-agnostic farm alerts from the daily forecast (thresholds are generic, not official warnings)."""
    A = []
    add = lambda level, typ, title, text, when=None: A.append(dict(level=level, type=typ, title=title, text=text, date=when))
    for d in days:
        if d["tmax"] >= 38:
            add("high", "heat", "Severe heat", f"Max {d['tmax']:.0f} °C: irrigate in early morning or evening, mulch, avoid spraying in midday heat.", d["date"])
        elif d["tmax"] >= 35:
            add("medium", "heat", "Hot day", f"Max {d['tmax']:.0f} °C: watch for moisture stress in young and flowering crops.", d["date"])
        if d["rain"] >= 64.5:
            add("high", "rain", "Heavy rain", f"About {d['rain']:.0f} mm expected: open field drains, delay fertiliser/spray, protect harvested produce.", d["date"])
        elif d["rain"] >= 30:
            add("medium", "rain", "Moderate-heavy rain", f"About {d['rain']:.0f} mm expected: check drainage and avoid fertiliser application before it.", d["date"])
        if d["wind"] >= 60:
            add("high", "wind", "Very strong wind", f"Winds up to {d['wind']:.0f} km/h: risk of lodging and damage to tall crops and nets.", d["date"])
        elif d["wind"] >= 40:
            add("medium", "wind", "Strong wind", f"Winds up to {d['wind']:.0f} km/h: avoid spraying (drift) and support tall crops.", d["date"])
        if d["tmin"] <= 5:
            add("medium", "cold", "Cold night", f"Minimum {d['tmin']:.0f} °C: frost-sensitive crops (e.g. tomato) may be damaged.", d["date"])
    for s, n in _runs([d["rain"] < 1 for d in days]):
        if n >= 10:
            add("high", "dry", "Long dry spell", f"{n} days without useful rain from {days[s]['date']}: plan assured irrigation and conserve soil moisture.", days[s]["date"])
        elif n >= 7:
            add("medium", "dry", "Dry spell", f"{n} dry days from {days[s]['date']}: plan irrigation for moisture-sensitive crops.", days[s]["date"])
    for s, n in _runs([d["rh"] >= 85 and 18 <= (d["tmax"] + d["tmin"]) / 2 <= 30 for d in days]):
        if n >= 3:
            add("medium", "disease", "Fungal disease conditions", f"{n} humid, mild days from {days[s]['date']}: blight, mildew and leaf-spot risk rises - scout fields and consult your KVK if spots appear.", days[s]["date"])
    soon = [d for d in days[:2] if d["pop"] >= 60 or d["rain"] >= 5]
    if soon:
        add("info", "spray", "Avoid spraying and fertiliser for now", f"Rain is likely on {soon[0]['date']}: sprays and fertiliser can wash off.", soon[0]["date"])
    order = {"high": 0, "medium": 1, "info": 2}
    A.sort(key=lambda a: (order[a["level"]], a["date"] or ""))
    return A


def spray_window(days):
    for d in days[:7]:
        if d["rain"] < 1 and d["pop"] < 30 and d["wind"] < 20:
            return dict(date=d["date"], reason=f"Dry (rain chance {d['pop']:.0f}%), light wind ({d['wind']:.0f} km/h) - good day for spraying, ideally early morning.")
    return dict(date=None, reason="No clearly dry, calm day in the next 7 days - spray only in short dry gaps and check the forecast each morning.")


def get_weather(city):
    now = time.time()
    hit = _CACHE.get(city)
    if hit and now - hit[0] < TTL:
        return hit[1]
    cl = CITIES[city]
    source = "open-meteo (live)"
    try:
        days, tmax, tmin, rain, pop, wind, rh_day, hourly = _fetch_live(cl["lat"], cl["lon"])
    except Exception:
        days, tmax, tmin, rain, pop, wind, rh_day, hourly = _simulate(city)
        source = "simulated (offline fallback)"
    dlist = [dict(date=d, tmax=round(a, 1), tmin=round(b, 1), rain=round(c, 1), pop=round(p), wind=round(w, 1), rh=round(r))
             for d, a, b, c, p, w, r in zip(days, tmax, tmin, rain, pop, wind, rh_day)]
    out = dict(source=source, features=_features(tmax, tmin, rain, hourly), days=dlist,
               alerts=make_alerts(dlist), spray=spray_window(dlist),
               summary=dict(avg_tmax=round(float(np.mean(tmax)), 1), avg_tmin=round(float(np.mean(tmin)), 1), total_rain=round(float(sum(rain)), 1),
                            rainy_days=int(sum(1 for r in rain if r >= 2.5)), max_wind=round(float(max(wind)), 1)))
    _CACHE[city] = (now, out)
    return out
