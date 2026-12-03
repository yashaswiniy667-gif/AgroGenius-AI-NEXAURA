"""Leaf disease analysis.

mode 'cnn'       : MobileNetV2 trained with train_disease_cnn.py (PlantVillage; tomato & maize).
mode 'heuristic' : colour-based lesion analysis (works for ANY crop, no model needed).
Severity (fraction of leaf area with lesions) is always computed from pixels.
"""
import base64
import io
import json

import numpy as np
from PIL import Image

from .config import CROP_TO_PV, MODEL_DIR

_CNN = None
_CNN_TRIED = False


def decode_image(b64):
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    img.load()
    return img.convert("RGB")


def lesion_analysis(img):
    im = img.resize((128, 128))
    hsv = np.asarray(im.convert("HSV")).astype(np.float32)
    hue = hsv[..., 0] * 360.0 / 255.0
    s, v = hsv[..., 1], hsv[..., 2]
    valid = (s > 45) & (v > 40)
    green = valid & (hue >= 70) & (hue <= 170)
    yellow = valid & (hue >= 45) & (hue < 70) & (v > 110)
    brown = valid & ((hue < 45) | (hue > 330))
    total = int((green | yellow | brown).sum())
    if total < 300:
        return None
    ly, lb = int(yellow.sum()), int(brown.sum())
    severity = (ly + lb) / total
    return dict(severity=float(min(0.9, severity)), yellow=ly / total, brown=lb / total)


def _load_cnn():
    global _CNN, _CNN_TRIED
    if _CNN_TRIED:
        return _CNN
    _CNN_TRIED = True
    mp, cp = MODEL_DIR / "disease_cnn.keras", MODEL_DIR / "class_names.json"
    if mp.exists() and cp.exists():
        try:
            import tensorflow as tf  # optional dependency
            _CNN = (tf.keras.models.load_model(mp), json.load(open(cp)))
        except Exception:
            _CNN = None
    return _CNN


def disease_key(label):
    l = label.lower()
    if "healthy" in l:
        return "healthy"
    for k, kw in [("early_blight", "early_blight"), ("late_blight", "late_blight"),
                  ("bacterial_spot", "bacterial"), ("curl_virus", "curl"),
                  ("rust", "rust")]:
        if kw in l:
            return k
    return "leaf_spot"


def analyze(img, crop):
    """Returns dict(mode, key, label, confidence, severity, top3) or dict(error=...)."""
    la = lesion_analysis(img)
    if la is None:
        return dict(error="no_leaf")
    sev = la["severity"]
    cnn = _load_cnn() if crop in CROP_TO_PV else None
    if cnn is not None:
        model, classes = cnn
        arr = np.asarray(img.resize((224, 224)), dtype=np.float32)[None]
        probs = model.predict(arr, verbose=0)[0]
        order = np.argsort(probs)[::-1][:3]
        top = [dict(label=classes[i], p=float(probs[i])) for i in order]
        label = classes[order[0]]
        match = label.startswith(CROP_TO_PV[crop])
        return dict(mode="cnn", key=disease_key(label), label=label, confidence=float(probs[order[0]]),
                    severity=0.0 if disease_key(label) == "healthy" else max(sev, 0.1),
                    top3=top, crop_mismatch=not match)
    if sev < 0.04:
        key = "healthy"
    elif la["brown"] >= la["yellow"]:
        key = "leaf_spot"
    else:
        key = "yellowing"
    return dict(mode="heuristic", key=key, label=key, confidence=0.5,
                severity=0.0 if key == "healthy" else sev, top3=[], crop_mismatch=False)
