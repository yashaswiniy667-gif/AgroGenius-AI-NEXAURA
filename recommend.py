"""Orchestrates: soil values + location -> top-5 crop recommendations with economics."""
from ..config import CROPS
from . import economics, ml, suitability
from .analysis import classify, level_of
from .climate import climate_for
from .reference import DISTRICTS, IRRIGATION, SEASONS, SOIL_PROFILE, SOIL_TYPES

CORE = ["ph", "n", "p", "k", "oc", "ec"]
W_RULE, W_ML = 0.5, 0.5


def validate_location(loc):
    out = {}
    clean = lambda s, n: "".join(ch for ch in str(s or "") if ch.isprintable()).strip()[:n]
    out["state"] = clean(loc.get("state"), 60)
    out["district"] = clean(loc.get("district"), 60)
    out["taluk"] = clean(loc.get("taluk"), 60)
    out["village"] = clean(loc.get("village"), 80)
    try:
        area = float(loc.get("area_acres"))
    except (TypeError, ValueError):
        raise ValueError("Land area must be a number (acres).")
    if not 0.1 <= area <= 1000:
        raise ValueError("Land area must be between 0.1 and 1000 acres.")
    out["area_acres"] = area
    if loc.get("irrigation") not in IRRIGATION:
        raise ValueError("Please choose the irrigation availability.")
    out["irrigation"] = loc["irrigation"]
    if loc.get("season") not in SEASONS:
        raise ValueError("Please choose the intended planting season.")
    out["season"] = loc["season"]
    st = loc.get("soil_type") or ""
    if st and st not in SOIL_TYPES:
        raise ValueError("Unknown soil type.")
    out["soil_type"] = st or None
    cl = loc.get("climate") or {}
    base = climate_for(out["state"], out["district"], out["season"]) or {}
    clim = {}
    for key, lo, hi, nm in (("temp", 5, 45, "temperature"), ("rain", 0, 6000, "rainfall"), ("rh", 10, 100, "humidity")):
        v = cl.get(key, base.get(key))
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"Please enter the seasonal {nm} (no default is available for this location).")
        if not lo <= v <= hi:
            raise ValueError(f"Seasonal {nm} must be between {lo} and {hi}.")
        clim[key] = v
    clim["source"] = base.get("source") if base and all(cl.get(k) in (None, "") or float(cl[k]) == base.get(k) for k in ("temp", "rain", "rh")) else "Entered by the farmer"
    out["climate"] = clim
    return out


def recommend(values, ratings, loc, top_n=5):
    """values: canonical soil values; ratings: analysis.classify output; loc: validate_location output."""
    levels = {k: level_of(ratings, k) for k in CORE}
    for r in ratings:                                   # micronutrients: 'low' when deficient
        if r["key"] in ("s", "zn", "fe", "cu", "mn", "b"):
            levels[r["key"]] = "low" if r["status"] == "Deficient" else "high"
    climate, irr, season, soil_type = loc["climate"], loc["irrigation"], loc["season"], loc["soil_type"]
    probs, miss = ml.predict_proba(values, climate, irr != "none", season, soil_type)
    pmax = max(probs.values()) or 1.0
    ml_order = sorted(probs, key=lambda c: -probs[c])
    rows = []
    for crop in CROPS:
        su = suitability.evaluate(crop, values, levels, soil_type, climate, season, irr)
        rel = 100 * probs[crop] / pmax
        rows.append(dict(crop=crop, suit=su, ml_prob=probs[crop], ml_rel=rel, rank_score=W_RULE * su["score"] + W_ML * rel))
    rows.sort(key=lambda r: -r["rank_score"])
    top = rows[:top_n]
    out = []
    for i, r in enumerate(top, 1):
        crop, su = r["crop"], r["suit"]
        eco = economics.estimate(crop, values, climate, irr != "none", season, loc["area_acres"], soil_type=soil_type)
        cfg, sp = CROPS[crop], SOIL_PROFILE[crop]
        risks = list(su["cautions"][:3]) + list(sp["risks"])
        if cfg["price_vol"] >= 0.15:
            risks.append("Market price is volatile - revenue could differ a lot from the estimate")
        if eco["salinity_yield_factor"] < 1:
            risks.append(f"Salinity may reduce yield (estimate already reduced by {round((1 - eco['salinity_yield_factor']) * 100)}%)")
        if eco["wait_weeks"] > 0:
            risks.append(f"Planting window starts in about {eco['wait_weeks']} weeks - conditions and prices may change by then")
        out.append(dict(
            rank=i, crop=crop, name=cfg["name"],
            suitability_score=su["score"], fit_label=("Good fit" if su["score"] >= 75 else "Moderate fit" if su["score"] >= 55 else "Poor fit"),
            suitability_score_=None, suitability_note="Rule-based agronomic fit (0-100): 40% soil, 35% climate, 25% season",
            ml_probability=round(r["ml_prob"], 4), ml_rank=ml_order.index(crop) + 1, ml_agrees=ml_order.index(crop) < top_n,
            ml_note="Share of Random-Forest votes among the 13 catalogue crops - a relative likelihood, not a confidence or a guarantee",
            overall_score=round(r["rank_score"], 1),
            why=su["reasons"][:4] or ["It is the best available match among the catalogue crops for the conditions given"],
            soil_suitability=dict(score=su["soil_fit"], items={k: v for k, v in su["components"].items() if k in ("pH", "Salinity", "Nutrients (N-P-K)", "Organic carbon", "Soil type")},
                                  params_used=su["soil_params_used"]),
            climate_suitability=dict(score=su["climate_fit"], items={k: v for k, v in su["components"].items() if k in ("Temperature", "Water (rain + irrigation)", "Humidity")},
                                     season_fit=su["season_fit"]),
            economics=eco, risks=risks[:6], cap_reason=su["cap_reason"], cautions=su["cautions"]))
    n_good = sum(1 for t in out if t["suitability_score"] >= 55)
    fit_warning = None
    if n_good < len(out):
        fit_warning = (f"Only {n_good} of the top {len(out)} crops are a moderate or better fit for these conditions. "
                       "Crops marked 'Poor fit' are shown only for completeness - consider assured irrigation or a different season.")
    n_core = sum(1 for k in CORE if k in values)
    missing = [k.upper() if k != "oc" else "OC" for k in CORE if k not in values]
    metrics = ml.get_model()["metrics"]
    return dict(
        top=out, fit_warning=fit_warning, evidence=dict(core_used=n_core, core_total=len(CORE), missing=missing,
                               warning=("Only %d of 6 core soil parameters were available, so this recommendation relies mainly on climate, season and soil type." % n_core) if n_core < 4 else None),
        chart=dict(names=[t["name"]["en"] for t in out], suitability=[t["suitability_score"] for t in out],
                   ml=[round(t["ml_probability"] * 100, 1) for t in out], yield_p50=[round(t["economics"]["yield_p50"], 2) for t in out],
                   yield_p10=[round(t["economics"]["yield_p10"], 2) for t in out], yield_p90=[round(t["economics"]["yield_p90"], 2) for t in out],
                   cost=[round(t["economics"]["cost"]) for t in out], revenue=[round(t["economics"]["revenue"]) for t in out],
                   profit=[round(t["economics"]["profit"]) for t in out]),
        model=dict(metrics=metrics, definition=("Ranking score = 50% rule-based suitability + 50% ML relative likelihood. "
                   "'Suitability score' is a transparent agronomic fit; 'ML probability' is the Random-Forest vote share. Neither is a confidence."),
                   data_note="The ML model was trained on synthetic samples drawn from agronomic priors unless data/crop_training.csv is provided; "
                             "validation shows how well it learned those priors, not real farm outcomes."),
        location_used=dict(climate=climate, season=season, irrigation=irr, soil_type=soil_type, area_acres=loc["area_acres"]),
        assumptions=["Costs and prices are indicative state-level placeholders - update config.py with local values.",
                     "Yield estimates assume standard fertiliser management and exclude pest, disease and extreme-weather losses.",
                     "Profit range (P10-P90) reflects yield-model and price uncertainty only.",
                     "Cost excludes land rent, family labour and loan interest."])
