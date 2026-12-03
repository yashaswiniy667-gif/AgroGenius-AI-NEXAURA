"""Transparent, rule-based agronomic SUITABILITY SCORE (0-100) - separate from the ML probability.

score = 0.40 * soil_fit + 0.35 * climate_fit + 0.25 * season_fit  (weights are documented, editable)
Each component is built from interpretable sub-scores shown to the farmer. Missing soil values are
skipped (weights renormalised) and reported as reduced evidence - they are never invented.
"""
from ..config import CROPS
from .analysis import LEVELS
from .reference import IRR_COMPENSATION, RESIDUAL_SEASONS, SOIL_PROFILE, SOIL_TYPES

W_SOIL, W_CLIMATE, W_SEASON = 0.40, 0.35, 0.25
MICRO_NAMES = dict(s="sulphur", zn="zinc", fe="iron", cu="copper", mn="manganese", b="boron")


def band(x, lo, hi, soft):
    if lo <= x <= hi:
        return 100.0
    d = (lo - x) if x < lo else (x - hi)
    return max(0.0, 100.0 * (1 - d / soft))


def _wavg(parts):
    """parts: list of (score, weight, name)"""
    if not parts:
        return None
    tw = sum(w for _, w, _ in parts)
    return sum(s * w for s, w, _ in parts) / tw


def residual_moisture(crop, soil_type, season):
    """Rabi crops on deep black soil can use moisture stored from the monsoon (assumption, flagged to the farmer)."""
    return bool(SOIL_PROFILE[crop].get("residual")) and soil_type == "black" and season in RESIDUAL_SEASONS


def evaluate(crop, vals, levels, soil_type, climate, season, irrigation):
    c, sp = CROPS[crop], SOIL_PROFILE[crop]
    name = c["name"]["en"]
    reasons, cautions, parts_soil, detail = [], [], [], {}
    caps = []

    # ---- soil ----
    if "ph" in vals:
        lo, hi = c["ph_opt"]
        s = band(vals["ph"], lo, hi, 1.5)
        parts_soil.append((s, 0.30, "pH")); detail["pH"] = round(s)
        if s == 100: reasons.append(f"pH {vals['ph']:.1f} is inside the {lo}-{hi} range preferred by {name}")
        elif s < 60: cautions.append(f"pH {vals['ph']:.1f} is outside the {lo}-{hi} range preferred by {name}")
        if min(abs(vals['ph'] - lo), abs(vals['ph'] - hi)) > 2.0 and not (lo <= vals['ph'] <= hi):
            caps.append((35, "soil pH is far outside the crop's range"))
    if "ec" in vals:
        L = sp["ec_limit"]; e = vals["ec"]
        s = 100.0 if e <= 0.5 * L else (100 - 50 * (e - 0.5 * L) / (0.5 * L) if e <= L else max(0.0, 50 - 50 * (e - L) / L))
        parts_soil.append((s, 0.20, "EC")); detail["Salinity"] = round(s)
        if e <= L: reasons.append(f"EC {e:.2f} dS/m is within the salinity this crop tolerates (about {L:g} dS/m)")
        else: cautions.append(f"EC {e:.2f} dS/m is above the ~{L:g} dS/m this crop tolerates - yield loss likely")
        if e >= 2 * L:
            caps.append((30, "salinity is far above the crop's tolerance"))
    nut = []
    for k, nm in (("n", "nitrogen"), ("p", "phosphorus"), ("k", "potassium")):
        if k == "n" and sp["fixes_n"]:
            continue
        lv = levels.get(k)
        if lv is None:
            continue
        gap = max(0, LEVELS[sp["demand"][k]] - LEVELS[lv])
        nut.append(100 - 25 * gap)
        if gap >= 1: cautions.append(f"{nm} is {lv} but {name} has {sp['demand'][k]} demand (can be corrected with fertiliser)")
    if nut:
        parts_soil.append((sum(nut) / len(nut), 0.25, "NPK")); detail["Nutrients (N-P-K)"] = round(sum(nut) / len(nut))
        if min(nut) == 100: reasons.append("available N-P-K levels meet this crop's demand")
    if levels.get("oc"):
        s = {"low": 70, "medium": 90, "high": 100}[levels["oc"]]
        parts_soil.append((s, 0.10, "OC")); detail["Organic carbon"] = s
    if soil_type in SOIL_TYPES:
        s = 100 if soil_type in sp["soil_types"] else 60
        parts_soil.append((s, 0.15, "type")); detail["Soil type"] = s
        if s == 100: reasons.append(f"{SOIL_TYPES[soil_type].lower()} is well suited to {name}")
        else: cautions.append(f"{SOIL_TYPES[soil_type].lower()} is not the preferred soil type for {name}")
    soil_fit = _wavg(parts_soil)
    micro_def = [m for m in sp["micro"] if levels.get(m) == "low"]
    if soil_fit is not None and micro_def:
        soil_fit = max(0.0, soil_fit - 7 * len(micro_def))
        cautions.append(f"{name} is sensitive to {', '.join(MICRO_NAMES[m] for m in micro_def)} deficiency, which your report shows")
    n_soil = len(parts_soil)

    # ---- climate ----
    t_lo, t_hi = c["t_opt"]
    s_t = band(climate["temp"], t_lo, t_hi, 8)
    r_lo, r_hi = c["rain_opt"]; rain = climate["rain"]
    comp = IRR_COMPENSATION.get(irrigation, 0.0)
    resid = residual_moisture(crop, soil_type, season)
    if resid and rain < r_lo:
        s_w, water_txt = 85.0, "it can use soil moisture stored from the monsoon in black soil (depends on how good the monsoon was)"
    elif rain >= r_lo:
        s_w = 100.0 if rain <= 1.5 * r_hi else max(0.0, 100 * (1 - (rain - 1.5 * r_hi) / (1.5 * r_hi)))
        water_txt = "rainfall meets the crop's water need" if s_w == 100 else "rainfall is much higher than this crop needs (waterlogging/disease risk)"
    else:
        deficit = (r_lo - rain) / r_lo
        eff = deficit * (1 - comp)
        s_w = max(0.0, 100 * (1 - 1.3 * eff))
        water_txt = ("rainfall is below the crop's water need" + ("" if comp == 0 else ", partly or fully covered by your irrigation")) if s_w < 100 else "irrigation covers the water gap"
    if s_w < 20:
        caps.append((45, "water supply is far below the crop's need"))
    elif s_w < 40:
        caps.append((60, "water supply is well below the crop's need"))
    rh_lo, rh_hi = sp["rh"]
    s_h = band(climate["rh"], rh_lo, rh_hi, 30)
    climate_fit = (0.40 * s_t + 0.45 * s_w + 0.15 * s_h)
    detail.update({"Temperature": round(s_t), "Water (rain + irrigation)": round(s_w), "Humidity": round(s_h)})
    if s_t == 100: reasons.append(f"mean temperature {climate['temp']:.1f} C is within {name}'s {t_lo}-{t_hi} C range")
    elif s_t < 60: cautions.append(f"mean temperature {climate['temp']:.1f} C is outside {name}'s {t_lo}-{t_hi} C range")
    (reasons if s_w >= 90 else cautions).append(water_txt + f" ({rain:.0f} mm in season)")

    # ---- season ----
    season_fit = float(sp["seasons"].get(season, 0))
    if season_fit == 100: reasons.append(f"{season.capitalize()} is a main season for {name}")
    elif season_fit > 0: cautions.append(f"{season.capitalize()} is possible but not the main season for {name}")
    else:
        cautions.append(f"{name} is not normally grown in {season}")
        caps.append((15, "not a recognised season for this crop"))

    soil_used = soil_fit if soil_fit is not None else 60.0   # neutral when no soil value available
    score = W_SOIL * soil_used + W_CLIMATE * climate_fit + W_SEASON * season_fit
    cap_reason = None
    for cap, why in caps:
        if score > cap:
            score, cap_reason = cap, why
    return dict(score=round(score, 1), soil_fit=None if soil_fit is None else round(soil_fit, 1), climate_fit=round(climate_fit, 1),
                season_fit=round(season_fit, 1), components=detail, reasons=reasons, cautions=cautions, soil_params_used=n_soil,
                cap_reason=cap_reason)
