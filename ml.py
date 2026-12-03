"""Random-Forest crop recommender.

IMPORTANT (honest labelling): without a public dataset of lab-report soil values linked to
crops that were actually grown successfully, this model is trained on data SAMPLED FROM
AGRONOMIC PRIORS (reference.SOIL_PROFILE + zone climates + crop requirements in config).
Its validation scores therefore measure how well the model learns those priors, NOT real-world
farm outcomes. Drop a real dataset at data/crop_training.csv to retrain on real data.
Columns: crop,n,p,k,ph,ec,oc,temp,rh,rain,irrigated,season,soil_type  (N,P,K in kg/ha)
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split

from ..config import CROPS, DATA_DIR, MODEL_DIR
from .reference import FERTILITY, SEASONS, SOIL_PROFILE, SOIL_TYPES, ZONES

SOIL_FEATS = ["n", "p", "k", "ph", "ec", "oc"]
SEASON_LIST = list(SEASONS)
STYPE_LIST = list(SOIL_TYPES)
FEATURES = SOIL_FEATS + ["temp", "rh", "rain", "irrigated"] + [f"s_{s}" for s in SEASON_LIST] + [f"t_{t}" for t in STYPE_LIST]
CROP_LIST = list(CROPS)
_VERSION = 4
_IRR_P = {"high": 0.85, "medium": 0.5, "low": 0.2}


def row_features(vals, climate, irrigated, season, soil_type, medians):
    """vals: canonical soil values (missing -> median). Returns (feature list, n_missing_soil)."""
    row, miss = [], 0
    for f in SOIL_FEATS:
        v = vals.get(f)
        if v is None:
            miss += 1
            v = medians[f]
        row.append(float(v))
    row += [float(climate["temp"]), float(climate["rh"]), float(climate["rain"]), 1.0 if irrigated else 0.0]
    row += [1.0 if season == s else 0.0 for s in SEASON_LIST]
    row += [1.0 if soil_type == t else 0.0 for t in STYPE_LIST]
    return row, miss


def generate_prior_data(n_per_crop=700, seed=21):
    rng = np.random.default_rng(seed)
    rows = []
    for crop in CROP_LIST:
        sp, cfg = SOIL_PROFILE[crop], CROPS[crop]
        seasons = [s for s, fit in sp["seasons"].items() if fit > 0]
        w = np.array([sp["seasons"][s] for s in seasons], float); w /= w.sum()
        for _ in range(n_per_crop):
            # nutrients are correctable with fertiliser, so only weakly tied to the crop: 50% own class, 50% any class
            fert = FERTILITY[sp["fertility"] if rng.random() < 0.5 else rng.choice(list(FERTILITY))]
            season = rng.choice(seasons, p=w)
            zone = rng.choice(sp["zones"])
            z = ZONES[zone][season]
            stype = rng.choice(sp["soil_types"]) if rng.random() > 0.08 else rng.choice(STYPE_LIST)
            ph_lo, ph_hi = cfg["ph_opt"]
            ph = float(np.clip(rng.uniform(ph_lo - 0.7, ph_hi + 0.7), 4.0, 9.2))
            # salinity: same field distribution for every crop, but nobody grows a crop far above its tolerance
            # (otherwise low EC would wrongly look like "evidence" for salt-sensitive crops)
            while True:
                ec = float(np.clip(rng.lognormal(np.log(0.45), 0.8), 0.05, 6))
                if ec <= 1.5 * sp["ec_limit"]:
                    break
            n_ = rng.uniform(*fert["n"]); p_ = rng.uniform(*fert["p"]); k_ = rng.uniform(*fert["k"]); oc = rng.uniform(*fert["oc"])
            if stype == "sandy":
                oc *= 0.8; k_ *= 0.8
            if stype == "black":
                k_ *= 1.2; ph = min(9.2, ph + 0.3)
            if stype == "laterite":
                ph = max(4.0, ph - 0.5); p_ *= 0.7
            irr = rng.random() < (0.9 if sp["seasons"][season] < 100 else _IRR_P[sp["irrigation"]])
            rows.append(dict(crop=crop, n=n_, p=p_, k=k_, ph=ph, ec=ec, oc=oc,
                             temp=z["temp"] + rng.normal(0, 1.2), rh=float(np.clip(z["rh"] + rng.normal(0, 5), 20, 98)),
                             rain=z["rain"] * float(rng.lognormal(0, 0.25)), irrigated=int(irr), season=season,
                             soil_type=stype))
    return pd.DataFrame(rows)


def _matrix(df, medians, rng=None, augment=False):
    X = np.zeros((len(df), len(FEATURES)))
    for i, r in enumerate(df.itertuples(index=False)):
        vals = {f: getattr(r, f) for f in SOIL_FEATS}
        if augment and rng.random() < 0.25:               # teach the model to cope with missing lab values
            for f in rng.choice(SOIL_FEATS, size=int(rng.integers(1, 4)), replace=False):
                vals[f] = None
        st = r.soil_type if r.soil_type in STYPE_LIST else None
        X[i], _ = row_features(vals, dict(temp=r.temp, rh=r.rh, rain=r.rain), r.irrigated, r.season, st, medians)
    return X


def train(seed=5):
    csv = DATA_DIR / "crop_training.csv"
    if csv.exists():
        df = pd.read_csv(csv); source = f"real data: {csv.name} ({len(df)} rows)"
        df = df[df["crop"].isin(CROP_LIST)]
    else:
        df = generate_prior_data(); source = "synthetic samples drawn from agronomic priors (NOT real farm outcomes)"
    medians = {f: float(df[f].median()) for f in SOIL_FEATS}
    rng = np.random.default_rng(seed)
    y = df["crop"].map({c: i for i, c in enumerate(CROP_LIST)}).values
    Xtr_df, Xte_df, ytr, yte = train_test_split(df, y, test_size=0.2, stratify=y, random_state=seed)
    Xtr = _matrix(Xtr_df, medians, rng, augment=True)
    Xte = _matrix(Xte_df, medians, rng, augment=True)
    params = dict(n_estimators=300, min_samples_leaf=2, max_features="sqrt", class_weight="balanced_subsample", n_jobs=-1, random_state=seed)
    rf = RandomForestClassifier(**params).fit(Xtr, ytr)
    proba = rf.predict_proba(Xte)
    order = np.argsort(-proba, axis=1)
    top = lambda k: float(np.mean([yte[i] in rf.classes_[order[i, :k]] for i in range(len(yte))]))
    metrics = dict(top1=top(1), top3=top(3), top5=top(5), n_train=len(ytr), n_test=len(yte), n_crops=len(CROP_LIST), data_source=source,
                   chance_top1=1 / len(CROP_LIST), chance_top5=5 / len(CROP_LIST))
    final = RandomForestClassifier(**params).fit(np.vstack([Xtr, Xte]), np.concatenate([ytr, yte]))   # refit on all data for deployment
    imp = sorted(zip(FEATURES, final.feature_importances_), key=lambda t: -t[1])[:6]
    metrics["top_features"] = [(f, round(float(v), 3)) for f, v in imp]
    return dict(version=_VERSION, model=final, medians=medians, metrics=metrics, crops=CROP_LIST)


_MODEL = None


def get_model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    path = MODEL_DIR / "soil_crop_rf.joblib"
    if path.exists():
        try:
            b = joblib.load(path)
            if b.get("version") == _VERSION and b.get("crops") == CROP_LIST:
                _MODEL = b
                return b
        except Exception:
            pass
    b = train()
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(b, path)
    _MODEL = b
    return b


def predict_proba(vals, climate, irrigated, season, soil_type):
    """Returns ({crop: probability}, n_missing_soil). Probabilities sum to 1 over the catalogue crops:
    a relative likelihood among the crops this model knows - NOT a confidence that the crop will succeed."""
    b = get_model()
    x, miss = row_features(vals, climate, irrigated, season, soil_type if soil_type in STYPE_LIST else None, b["medians"])
    p = b["model"].predict_proba([x])[0]
    return {CROP_LIST[int(c)]: float(pr) for c, pr in zip(b["model"].classes_, p)}, miss
