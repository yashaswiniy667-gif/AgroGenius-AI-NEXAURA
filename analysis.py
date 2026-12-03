"""Verified values -> canonical values, ratings, soil-health summary, improvement advice."""
from .reference import EC_CLASSES, MICRO_CRITICAL, PARAMS, PH_CLASSES, REF
from .units import convert, validate

LEVELS = {"low": 0, "medium": 1, "high": 2}


def normalize_entries(entries):
    """entries: {key: {value, unit, basis}} as verified by the farmer.
    Returns (values{key: float canonical}, report{key: {...}}). Missing / invalid values are NOT filled in."""
    values, report = {}, {}
    for key, spec in PARAMS.items():
        e = entries.get(key) or {}
        raw = e.get("value")
        if raw in (None, ""):
            report[key] = dict(status="missing")
            continue
        try:
            raw = float(raw)
        except (TypeError, ValueError):
            report[key] = dict(status="invalid", message="Not a number")
            continue
        try:
            v, notes = convert(key, raw, e.get("unit") or spec["unit"], e.get("basis"))
        except ValueError as err:
            report[key] = dict(status="invalid", message=f"Unit problem: {err}")
            continue
        if not validate(key, v):
            report[key] = dict(status="invalid", canonical=v,
                               message=f"{v:g} {spec['unit']} is outside the plausible range {spec['lo']}-{spec['hi']}. Check the value and unit.")
            continue
        values[key] = v
        report[key] = dict(status="ok", canonical=v, unit=spec["unit"], notes=notes)
    return values, report


def _level3(v, low, high):
    return "low" if v < low else ("medium" if v <= high else "high")


def classify(values, methods=None, region="karnataka"):
    """Rate every available parameter. Returns list of dicts (only parameters that are present)."""
    methods = [m.lower() for m in (methods or [])]
    out = []
    if "ph" in values:
        v = values["ph"]
        label = next(l for lim, l in PH_CLASSES if v < lim)
        color = "green" if label == "Neutral" else ("amber" if label in ("Moderately acidic", "Moderately alkaline") else "red")
        expl = {
            "Strongly acidic": "Very acidic soil. Aluminium/manganese toxicity and low phosphorus, calcium and molybdenum availability are likely.",
            "Moderately acidic": "Slightly to moderately acidic: suits many crops, but acid-sensitive crops (e.g. onion, chickpea) may be affected.",
            "Neutral": "Near-neutral reaction: most nutrients are readily available to most crops.",
            "Moderately alkaline": "Alkaline reaction: availability of phosphorus, zinc, iron and manganese can be reduced.",
            "Strongly alkaline": "Strongly alkaline: possible sodicity (check ESP/SAR); micronutrient and phosphorus availability is poor.",
        }[label]
        out.append(dict(key="ph", label="Soil pH", value=v, unit="", status=label, color=color, explanation=expl,
                        reference="Strongly acidic <5.5, Moderately acidic 5.5-6.5, Neutral 6.5-7.5, Moderately alkaline 7.5-8.5, Strongly alkaline >8.5"))
    for key, nm, hi_good in (("n", "Available Nitrogen (N)", True), ("p", "Available Phosphorus (P)", True), ("k", "Available Potassium (K)", True)):
        if key in values:
            r = REF[key]
            lv = _level3(values[key], r["low"], r["high"])
            expl = {"low": "Below the sufficiency range - crops will usually respond to this nutrient.",
                    "medium": "Moderate supply - maintenance-level management is usually appropriate.",
                    "high": "Adequate to high supply - avoid unnecessary extra application."}[lv]
            if key == "p" and any("bray" in m or "mehlich" in m for m in methods):
                expl += " Note: this report seems to use a non-Olsen P method, so the P class above is only indicative."
            out.append(dict(key=key, label=nm, value=values[key], unit="kg/ha", status=lv.capitalize(), level=lv,
                            color={"low": "red", "medium": "amber", "high": "green"}[lv], explanation=expl, reference=r["text"]))
    if "oc" in values:
        r = REF["oc"]
        lv = _level3(values["oc"], r["low"], r["high"])
        expl = {"low": "Low organic carbon: weak soil structure and water holding, and low nutrient supply from organic matter.",
                "medium": "Medium organic carbon: building it further will improve fertility and water retention.",
                "high": "Good organic carbon level."}[lv]
        out.append(dict(key="oc", label="Organic Carbon (OC)", value=values["oc"], unit="%", status=lv.capitalize(), level=lv,
                        color={"low": "red", "medium": "amber", "high": "green"}[lv], explanation=expl, reference=r["text"]))
    if "ec" in values:
        v = values["ec"]
        label = next(l for lim, l in EC_CLASSES if v < lim)
        color = {"Normal": "green", "Slightly saline": "amber"}.get(label, "red")
        expl = {"Normal": "Salt level is safe for all crops.",
                "Slightly saline": "Salt-sensitive crops can be affected, especially at germination.",
                "Moderately saline": "Yield of many crops can be reduced; choose tolerant crops and manage leaching.",
                "Highly saline": "Most crops will be affected; reclamation and drainage are needed."}[label]
        out.append(dict(key="ec", label="Electrical Conductivity (EC)", value=v, unit="dS/m", status=label, color=color, explanation=expl,
                        reference="Normal <1, Slightly saline 1-2, Moderately saline 2-3, Highly saline >3 dS/m (1:2 soil:water extract)"))
    for key, (crit, text) in MICRO_CRITICAL.items():
        if key in values:
            v = values[key]
            lv = "Deficient" if v < crit else "Sufficient"
            out.append(dict(key=key, label=PARAMS[key]["label"], value=v, unit="ppm", status=lv, level="low" if lv == "Deficient" else "high",
                            color="red" if lv == "Deficient" else "green",
                            explanation=("Below the critical limit - crops sensitive to this nutrient may respond." if lv == "Deficient"
                                         else "Above the critical limit."), reference=text))
    return out


def summarize(ratings):
    by = {r["key"]: r for r in ratings}
    concerns, major = [], False
    if "ph" in by and by["ph"]["status"] not in ("Neutral", "Moderately acidic", "Moderately alkaline"):
        concerns.append(f"pH ({by['ph']['status'].lower()})"); major = True
    elif "ph" in by and by["ph"]["status"] != "Neutral":
        concerns.append(f"pH ({by['ph']['status'].lower()})")
    if "ec" in by and by["ec"]["status"] != "Normal":
        concerns.append(f"salinity ({by['ec']['status'].lower()})")
        major = major or by["ec"]["status"] in ("Moderately saline", "Highly saline")
    for k, nm in (("n", "nitrogen"), ("p", "phosphorus"), ("k", "potassium"), ("oc", "organic carbon")):
        if k in by and by[k].get("level") == "low":
            concerns.append(f"low {nm}")
    for k in MICRO_CRITICAL:
        if k in by and by[k]["status"] == "Deficient":
            concerns.append(f"{PARAMS[k]['label'].split(' (')[0].lower()} deficiency")
    if not concerns:
        rating, msg = "Good", "All evaluated parameters are in a desirable range."
    elif major or len(concerns) >= 3:
        rating, msg = "Needs correction", "Several or serious limitations were found: " + ", ".join(concerns) + "."
    else:
        rating, msg = "Needs attention", "Some limitations were found: " + ", ".join(concerns) + "."
    return dict(rating=rating, message=msg, concerns=concerns, evaluated=len(ratings),
                desirable=sum(1 for r in ratings if r["color"] == "green"))


def level_of(ratings, key):
    for r in ratings:
        if r["key"] == key:
            return r.get("level")
    return None


GENERAL = "Fertilizer rates depend on the crop, yield target, soil type and local recommendations - ask your KVK / state agriculture department (or your Soil Health Card) for exact doses."


def improvements(ratings, soil_type=None, irrigation=None):
    """Scientifically conservative advice. No fertilizer quantities are prescribed."""
    by = {r["key"]: r for r in ratings}
    items = []

    def add(cat, title, text, priority="medium"):
        items.append(dict(category=cat, title=title, text=text, priority=priority))

    if "n" in by and by["n"]["level"] == "low":
        add("Nutrient", "Nitrogen is low", "Apply nitrogen in split doses through the crop cycle instead of one heavy dose to reduce losses; combine with organic sources (FYM, compost, green manure) and include a legume in the rotation. " + GENERAL, "high")
    if "p" in by and by["p"]["level"] == "low":
        add("Nutrient", "Phosphorus is low", "Place phosphorus near the root zone (basal application). In alkaline or calcareous soils phosphorus is easily fixed, so organic matter and phosphate-solubilising biofertiliser can help. " + GENERAL, "high")
    if "k" in by and by["k"]["level"] == "low":
        add("Nutrient", "Potassium is low", "Apply potassium in split doses on light/sandy soils to limit leaching; return crop residues and organic manure. " + GENERAL, "medium")
    if "oc" in by and by["oc"]["level"] in ("low", "medium"):
        add("Organic matter", "Build soil organic matter" if by["oc"]["level"] == "low" else "Maintain and raise organic matter",
            "Add farmyard manure or compost, incorporate crop residues, grow and plough in green-manure crops (e.g. sunnhemp, dhaincha) and use mulch. Improvement is gradual - it takes several seasons of consistent addition.",
            "high" if by["oc"]["level"] == "low" else "medium")
    if "ph" in by:
        s = by["ph"]["status"]
        if s == "Strongly acidic":
            add("pH", "Correct strong acidity", "Liming is usually needed. The amount must come from a lime-requirement test (it depends on soil texture and buffering). Organic matter also helps buffer acidity.", "high")
        elif s == "Moderately acidic":
            add("pH", "Mildly acidic soil", "Acceptable for many crops. Consider liming only if you grow an acid-sensitive crop; confirm need with a lime-requirement test.", "low")
        elif s == "Moderately alkaline":
            add("pH", "Alkaline soil management", "Use organic matter and sulphur-containing fertilisers, split phosphorus, and watch for zinc and iron deficiency (foliar sprays are common). Use gypsum only if sodicity is confirmed by ESP/SAR.", "medium")
        elif s == "Strongly alkaline":
            add("pH", "Possible sodic soil", "Test exchangeable sodium (ESP/SAR). If sodic, a gypsum requirement test and drainage are needed before cropping; consult your soil testing laboratory.", "high")
    if "ec" in by and by["ec"]["status"] != "Normal":
        s = by["ec"]["status"]
        txt = {"Slightly saline": "Prefer salt-tolerant crops or varieties where possible, use good-quality irrigation water, avoid very light frequent irrigation that concentrates salts, and add organic matter.",
               "Moderately saline": "Choose salt-tolerant crops, leach salts with good-quality water where drainage allows, avoid saline irrigation water and mulch to reduce surface evaporation.",
               "Highly saline": "Reclamation needs drainage plus leaching with good-quality water; consult your soil scientist or state agriculture department before cropping."}[s]
        add("Salinity", s, txt, "high" if s != "Slightly saline" else "medium")
    micro_adv = {
        "zn": "Zinc deficiency: zinc sulphate is the usual remedy (soil or foliar), at rates set by local recommendations.",
        "fe": "Iron deficiency: more common in alkaline/calcareous or waterlogged soils; organic matter and foliar iron sprays per local guidance.",
        "s": "Sulphur deficiency: oilseeds and pulses respond most; sulphur-containing fertilisers (e.g. single super phosphate, gypsum) can supply it.",
        "b": "Boron deficiency: sunflower, groundnut, tomato and cotton are sensitive. Boron has a narrow safe range - use only at the locally recommended rate.",
        "cu": "Copper deficiency is uncommon; apply only on a confirmed test and local recommendation.",
        "mn": "Manganese deficiency is mostly seen in alkaline soils; foliar sprays are the usual correction per local guidance.",
    }
    defic = [k for k in micro_adv if k in by and by[k]["status"] == "Deficient"]
    for k in defic:
        add("Micronutrient", f"{PARAMS[k]['label']} is deficient", micro_adv[k] + " Do not apply micronutrients blindly; excess can be harmful.", "medium")
    # irrigation
    st = soil_type
    if st == "sandy":
        add("Irrigation", "Light, frequent irrigation", "Sandy soil holds little water: irrigate lightly and more often, and use mulch and organic matter to hold moisture.", "medium")
    elif st == "black":
        add("Irrigation", "Avoid waterlogging", "Black (clay-rich) soil holds water but drains slowly: use ridges/raised beds and field drains, and irrigate by soil moisture rather than a fixed calendar.", "medium")
    elif st == "red" or st == "laterite":
        add("Irrigation", "Conserve moisture", "Red/laterite soils drain quickly and crust easily: use mulch, contour bunds or furrows, and regular light irrigation.", "medium")
    elif st in ("alluvial", "loamy"):
        add("Irrigation", "Schedule by crop stage", "Loamy/alluvial soils store water well: irrigate at critical growth stages and avoid over-irrigation.", "low")
    if irrigation == "none":
        add("Irrigation", "Rain-fed farming", "Prefer drought-tolerant crops matched to the season's rainfall, conserve soil moisture (mulch, bunds, broad-bed furrows) and arrange protective irrigation at critical stages if any source is possible.", "medium")
    elif irrigation == "assured":
        add("Irrigation", "Use water efficiently", "Where possible use drip or sprinkler irrigation and schedule by crop stage; this saves water and reduces salt build-up and nutrient loss.", "low")
    if "ec" in by and by["ec"]["status"] != "Normal":
        add("Irrigation", "Water quality matters", "Irrigate with low-salinity water; periodic leaching irrigation may be needed to keep salts below the root zone.", "high")
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda i: order[i["priority"]])
    return items
