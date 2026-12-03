"""ML models: yield (with P10/P50/P90), crop-loss risk, price forecast.

Training data is SYNTHETIC (generated from agronomic rules) so the prototype
runs offline. Swap `make_*_data` with real datasets for production; the
rest of the pipeline stays identical.
"""
import joblib
import numpy as np
import pandas as pd
from datetime import date, timedelta
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor
from sklearn.linear_model import Ridge

from .config import CITIES, CROPS, DATA_DIR, MODEL_DIR

YIELD_FEATS = ["t_dev", "rain_def", "rain_exc", "ph_dev", "n_level", "irrigated", "humidity", "water_need"]
RISK_FEATS = ["heat_days", "dry_days", "heavy_days", "humidity", "disease_sev", "irrigated",
              "heat_sens", "drought_sens", "rain_sens"]
RISK_NEUTRAL = dict(heat_days=0, dry_days=3, heavy_days=0, humidity=65, disease_sev=0.0)
_VERSION = 5


def _dev(x, lo, hi):
    return np.maximum(0, np.maximum(lo - x, x - hi))


def yield_features(crop, temp, rain, humidity, ph, n_level, irrigated):
    c = CROPS[crop]
    t_dev = float(_dev(temp, *c["t_opt"]))
    r_lo, r_hi = c["rain_opt"]
    rain_def = max(0.0, r_lo - rain) / r_hi
    rain_exc = max(0.0, rain - r_hi) / r_hi
    ph_dev = float(_dev(ph, *c["ph_opt"]))
    return [t_dev, rain_def, rain_exc, ph_dev, n_level, float(irrigated), humidity, c["water_need"]]


# ----------------------------------------------------------------- synthetic data
def make_yield_data(n=6000, seed=7):
    rng = np.random.default_rng(seed)
    keys = list(CROPS)
    X, y = [], []
    for _ in range(n):
        k = keys[rng.integers(len(keys))]
        c = CROPS[k]
        temp = float(np.clip(rng.normal(26, 3.5), 14, 40))
        rain = rng.uniform(150, 1500)
        hum = rng.uniform(40, 90)
        ph = rng.uniform(4.5, 8.8)
        nl = rng.uniform(0, 1)
        irr = int(rng.integers(0, 2))
        f = yield_features(k, temp, rain, hum, ph, nl, irr)
        t_dev, rdef, rexc, ph_dev = f[0], f[1], f[2], f[3]
        f_t = np.exp(-0.012 * t_dev ** 2)
        f_r = np.exp(-2.2 * rdef * (1 - 0.7 * irr)) * np.exp(-1.2 * rexc)
        f_ph = np.exp(-0.35 * ph_dev ** 2)
        f_n = 0.55 + 0.5 * nl
        f_h = 1 - 0.006 * max(0, hum - 75)
        bonus = 1 + 0.08 * irr * c["water_need"]
        ratio = f_t * f_r * f_ph * f_n / 1.05 * f_h * bonus * rng.lognormal(0, 0.10)
        X.append(f)
        y.append(float(np.clip(ratio, 0.05, 1.4)))
    return np.array(X), np.array(y)


def make_risk_data(n=9000, seed=11):
    rng = np.random.default_rng(seed)
    keys = list(CROPS)
    X, y = [], []
    for _ in range(n):
        c = CROPS[keys[rng.integers(len(keys))]]
        heat = min(14, rng.poisson(2.0))
        dry = int(rng.integers(0, 15))
        heavy = min(14, rng.poisson(0.7))
        hum = rng.uniform(40, 95)
        sev = 0.0 if rng.random() < 0.35 else float(rng.beta(1, 4))
        irr = int(rng.integers(0, 2))
        z = (-3.2 + 0.30 * heat * c["heat_sens"] + 0.22 * dry * c["drought_sens"] * (1 - 0.6 * irr)
             + 0.9 * heavy * c["rain_sens"] + 0.03 * max(0, hum - 80) * c["rain_sens"] + 3.0 * sev)
        label = int(rng.random() < 1 / (1 + np.exp(-z)))
        X.append([heat, dry, heavy, hum, sev, irr, c["heat_sens"], c["drought_sens"], c["rain_sens"]])
        y.append(label)
    return np.array(X), np.array(y)


# ----------------------------------------------------------------- train / load
def train_all():
    Xy, yy = make_yield_data()
    params = dict(n_estimators=250, max_depth=3, learning_rate=0.06, subsample=0.8, random_state=1)
    yield_mid = GradientBoostingRegressor(**params).fit(Xy, yy)
    yield_lo = GradientBoostingRegressor(loss="quantile", alpha=0.1, **params).fit(Xy, yy)
    yield_hi = GradientBoostingRegressor(loss="quantile", alpha=0.9, **params).fit(Xy, yy)
    Xr, yr = make_risk_data()
    risk = GradientBoostingClassifier(n_estimators=150, max_depth=3, learning_rate=0.08,
                                      subsample=0.8, random_state=1).fit(Xr, yr)
    return dict(version=_VERSION, yield_mid=yield_mid, yield_lo=yield_lo, yield_hi=yield_hi, risk=risk)


_BUNDLE = None


def get_bundle():
    global _BUNDLE
    if _BUNDLE is not None:
        return _BUNDLE
    path = MODEL_DIR / "bundle.joblib"
    if path.exists():
        try:
            b = joblib.load(path)
            if b.get("version") == _VERSION:
                _BUNDLE = b
                return b
        except Exception:
            pass
    b = train_all()
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(b, path)
    _BUNDLE = b
    return b


# ----------------------------------------------------------------- yield
def predict_yield(crop, city, soil_n, soil_ph, irrigated):
    """Returns (p10, p50, p90) quintals per acre."""
    cl = CITIES[city]
    return predict_yield_climate(crop, cl["temp"], cl["rain"], cl["rh"], soil_n, soil_ph, irrigated)


def predict_yield_climate(crop, temp, rain, rh, soil_n, soil_ph, irrigated):
    """Same as predict_yield but with explicit seasonal climate (used by the Soil Analyzer)."""
    b = get_bundle()
    f = np.array([yield_features(crop, temp, rain, rh, soil_ph, soil_n, irrigated)])
    base = CROPS[crop]["base_yield"]
    vals = sorted(float(m.predict(f)[0]) * base for m in (b["yield_lo"], b["yield_mid"], b["yield_hi"]))
    vals = [max(0.05 * base, v) for v in vals]
    return tuple(vals)


# ----------------------------------------------------------------- risk
def risk_vector(crop, wx_feats, disease_sev, irrigated):
    c = CROPS[crop]
    return [wx_feats["heat_days"], wx_feats["dry_days"], wx_feats["heavy_days"], wx_feats["humidity"],
            disease_sev, float(irrigated), c["heat_sens"], c["drought_sens"], c["rain_sens"]]


def predict_risk(crop, wx_feats, disease_sev, irrigated):
    """Returns (probability of >=15% crop loss, drivers list sorted by impact)."""
    b = get_bundle()
    vec = risk_vector(crop, wx_feats, disease_sev, irrigated)
    p = float(b["risk"].predict_proba([vec])[0][1])
    labels = {"heat_days": "heat", "dry_days": "dry_spell", "heavy_days": "heavy_rain",
              "humidity": "humidity", "disease_sev": "disease"}
    drivers = []
    for feat, lab in labels.items():
        alt = list(vec)
        alt[RISK_FEATS.index(feat)] = RISK_NEUTRAL[feat]
        p_alt = float(b["risk"].predict_proba([alt])[0][1])
        drivers.append(dict(factor=lab, impact=round(max(0.0, p - p_alt), 4)))
    drivers.sort(key=lambda d: -d["impact"])
    return p, drivers


# ----------------------------------------------------------------- price forecast
HORIZON = 30  # weeks


def _monday(d):
    return d - timedelta(days=d.weekday())


def _synthetic_prices(crop, weeks=156, seed=None):
    c = CROPS[crop]
    rng = np.random.default_rng(seed if seed is not None else sum(ord(ch) for ch in crop) * 37 + 5)
    end = _monday(date.today())
    dates = [end - timedelta(weeks=weeks - 1 - i) for i in range(weeks)]
    ar, vals = 0.0, []
    for i, d in enumerate(dates):
        doy = d.timetuple().tm_yday
        seas = c["price_amp"] * np.cos(2 * np.pi * (doy - c["price_peak_doy"]) / 365.25)
        ar = 0.85 * ar + rng.normal(0, c["price_vol"] * 0.35)
        vals.append(c["base_price"] * np.exp(seas + 0.0004 * i + ar))
    return pd.Series(vals, index=pd.to_datetime(dates))


def load_price_series(crop):
    """Real data hook: put data/prices/<crop>.csv with columns date,modal_price (Rs/quintal)."""
    p = DATA_DIR / "prices" / f"{crop}.csv"
    if p.exists():
        df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
        s = df.set_index("date")["modal_price"].resample("W-MON").mean().interpolate().dropna()
        if len(s) >= 30:
            return s, "agmarknet_csv"
    return _synthetic_prices(crop), "synthetic"


def _pfeat(logp, i, d):
    doy = d.timetuple().tm_yday
    w = 2 * np.pi * doy / 365.25
    return [i / 156.0, np.sin(w), np.cos(w), np.sin(2 * w), np.cos(2 * w), logp[i - 1], logp[i - 2]]


_PRICE_CACHE = {}


def price_forecast(crop):
    if crop in _PRICE_CACHE and _PRICE_CACHE[crop][0] == date.today():
        return _PRICE_CACHE[crop][1]
    s, source = load_price_series(crop)
    logp = list(np.log(s.values))
    dates = list(s.index)
    X = np.array([_pfeat(logp, i, dates[i]) for i in range(2, len(logp))])
    y = np.array(logp[2:])
    m = Ridge(alpha=0.5).fit(X, y)
    sigma = float(np.std(y - m.predict(X)))
    lp = list(logp)
    mid, lo, hi = [], [], []
    last = dates[-1]
    for h in range(0, HORIZON + 1):
        d = last + timedelta(weeks=h)
        if h == 0:
            val = lp[-1]
        else:
            lp.append(0)  # placeholder index for current
            val = float(m.predict(np.array([_pfeat(lp, len(lp) - 1, d)]))[0])
            lp[-1] = val
        sd = sigma * float(np.sqrt((1 - 0.85 ** (2 * max(1, h))) / (1 - 0.85 ** 2)))  # mean-reverting (AR1) uncertainty
        mid.append(float(np.exp(val)))
        lo.append(float(np.exp(val - 1.2816 * sd)))
        hi.append(float(np.exp(val + 1.2816 * sd)))
    out = dict(source=source,
               hist_dates=[d.strftime("%Y-%m-%d") for d in dates[-52:]],
               hist=[float(v) for v in s.values[-52:]],
               fc_dates=[(last + timedelta(weeks=h)).strftime("%Y-%m-%d") for h in range(HORIZON + 1)],
               mid=mid, lo=lo, hi=hi)
    _PRICE_CACHE[crop] = (date.today(), out)
    return out
