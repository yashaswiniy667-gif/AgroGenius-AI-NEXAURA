"""Real Deep-Learning Crop Disease Detection.

Uses a trained TensorFlow/Keras CNN (EfficientNetB0 or MobileNetV3) saved by train_disease_cnn.py:
  - models/disease_cnn.keras
  - models/class_names.json
  - models/disease_model_config.json

Never uses colour-percentage heuristics as disease diagnosis.
If no trained model is present, reports `mode='model_not_configured'` honestly.
If confidence is below the calibrated threshold, returns `mode='uncertain'`.
"""
import base64
import hashlib
import io
import json
from typing import Any, Dict, Optional

import numpy as np
from PIL import Image

from .config import CROPS, MODEL_DIR
from .disease_kb import (
    generic_kvk_fallback,
    get_crop_questions,
    get_disease_record,
    get_knowledge_entry,
    score_guided_symptoms,
)

try:
    from models import model_loader
except ImportError:  # pragma: no cover
    model_loader = None  # type: ignore

UNCERTAIN_MSG = "Not sure - please retake the photo in good light or consult your KVK"
FALLBACK_LABEL = (
    "Estimated from leaf colour only (AI model not available for this crop). "
    "Please confirm with your local KVK / agriculture officer."
)


def decode_image(b64: str) -> Image.Image:
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    raw = base64.b64decode(b64)
    try:
        import cv2
        bgr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if bgr is not None:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            return Image.fromarray(rgb)
    except ImportError:
        pass
    img = Image.open(io.BytesIO(raw))
    img.load()
    return img.convert("RGB")


def _preprocess_for_cnn(img: Image.Image, input_size: tuple) -> np.ndarray:
    """Resize and format RGB float32 array identically to train_disease_cnn.py."""
    rgb = np.asarray(img, dtype=np.uint8)
    try:
        import cv2
        resized = cv2.resize(rgb, input_size, interpolation=cv2.INTER_AREA)
    except ImportError:
        resized = np.asarray(img.resize(input_size), dtype=np.uint8)
    return resized.astype(np.float32)[None]


def image_sha256(b64: str) -> str:
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    return hashlib.sha256(base64.b64decode(b64)).hexdigest()


def lesion_analysis(img: Image.Image) -> Optional[Dict[str, float]]:
    """Measure green vs yellow/brown leaf pixel fractions for non-leaf guard and heuristic fallback."""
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


def has_leaf_content(img: Image.Image) -> bool:
    """Reject blank, uniform, or non-plant images before running CNN inference."""
    return lesion_analysis(img) is not None


def _load_cnn():
    if model_loader is None:
        return None
    res = model_loader.load_trained_model(force=False)
    if res["loaded"] and res["model"] is not None:
        cfg = dict(res["metadata"] or {})
        if res.get("model_card"):
            cfg["model_card"] = res["model_card"]
        return (res["model"], res["classes"], cfg)
    return None


def reset_model_cache() -> None:
    if model_loader is not None:
        model_loader.clear_cache()


def supported_crops_from_classes(classes: list) -> list:
    """Infer which AgroGenius crop keys are supported by the loaded model's class list."""
    found = []
    for crop_key in CROPS:
        if any(_label_matches_crop(cls, crop_key) for cls in classes):
            found.append(crop_key)
    return found


def model_status() -> Dict[str, Any]:
    st = model_loader.get_status() if model_loader is not None else {
        "trained": False, "loaded": False, "status": "Model Not Configured", "error": "model_loader missing", "metadata": None, "model_card": None, "classes": []
    }
    meta = st.get("metadata") or {}
    card = st.get("model_card") or {}
    classes = st.get("classes") or []
    card_crops = card.get("crops_supported") if isinstance(card.get("crops_supported"), list) else None
    sup_crops = [c for c in CROPS if c in card_crops] if (st["loaded"] and card_crops) else (supported_crops_from_classes(classes) if st["loaded"] else [])
    est_crops = [c for c in CROPS if c not in sup_crops]
    return {
        "trained": st["loaded"],
        "loaded": st["loaded"],
        "status": st["status"],
        "mode": "cnn" if st["loaded"] else "heuristic_fallback",
        "message": st["error"] or "Model loaded and validated.",
        "model_version": card.get("model_version") or meta.get("model_version"),
        "architecture": card.get("architecture") or meta.get("architecture", "MobileNetV2"),
        "confidence_threshold": float(card.get("confidence_threshold") or meta.get("confidence_threshold", 0.60)),
        "num_classes": len(classes),
        "classes": classes,
        "supported_crops": sup_crops,
        "estimate_only_crops": est_crops,
        "model_card": card or None,
        "test_accuracy": card.get("test_accuracy"),
        "metrics_test": (st.get("evaluation") or {}),
        "setup_command": "python train_disease_cnn.py",
    }


def disease_key(label: str) -> str:
    l = (label or "").lower()
    if "healthy" in l:
        return "healthy"
    for kw, key in (
        ("bacterial_blight", "bacterial_blight"),
        ("bacterial", "bacterial_blight"),
        ("alternaria", "alternaria_leaf_spot"),
        ("early_blight", "early_blight"),
        ("late_blight", "late_blight"),
        ("blast", "leaf_blast"),
        ("curl", "curl_virus"),
        ("rust", "rust"),
    ):
        if kw in l:
            return key
    return l.split("___")[-1].strip().replace(" ", "_")


def _label_matches_crop(label: str, crop: str) -> bool:
    l = (label or "").lower()
    c = (crop or "").lower()
    aliases = {
        "paddy": ("paddy", "rice", "oryza"),
        "maize": ("maize", "corn"),
    }.get(c, (c,))
    return any(a in l for a in aliases)


def _heuristic_fallback(la: Dict[str, float], crop: str, reason: str, answers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    questions = get_crop_questions(crop)
    if answers is not None:
        scored = score_guided_symptoms(crop, answers, la)
        if scored["status"] == "unreviewed_crop":
            return {
                "mode": "unreviewed_crop",
                "source": "symptom_check",
                "is_fallback": True,
                "key": None,
                "label": None,
                "confidence": 0.0,
                "confidence_label": "Symptom check + colour estimate",
                "severity": la["severity"],
                "diagnosis_list": [],
                "kb_entry": scored["kb_entry"],
                "questions": questions,
                "message": "No reviewed disease entry yet for this crop. Please consult your local KVK / agriculture officer.",
            }
        if scored["status"] == "inconclusive":
            return {
                "mode": "inconclusive",
                "source": "symptom_check",
                "is_fallback": True,
                "key": None,
                "label": None,
                "confidence": 0.3,
                "confidence_label": "Symptom check + colour estimate",
                "severity": la["severity"],
                "diagnosis_list": [],
                "kb_entry": generic_kvk_fallback(crop),
                "questions": questions,
                "message": "Symptoms are inconclusive. Please consult your local KVK / agriculture officer.",
            }
        cands = scored["candidates"]
        top = cands[0]
        return {
            "mode": "symptom_check",
            "source": "symptom_check",
            "is_fallback": True,
            "key": top["disease_key"],
            "label": top["name_en"],
            "healthy": top["disease_key"] == "healthy",
            "confidence": top["confidence"],
            "confidence_label": "Symptom check + colour estimate",
            "severity": 0.0 if top["disease_key"] == "healthy" else la["severity"],
            "diagnosis_list": cands,
            "kb_entry": top["kb_entry"],
            "questions": questions,
            "fallback_notice": FALLBACK_LABEL,
            "fallback_reason": reason,
        }

    sev = la["severity"]
    if sev < 0.04:
        key = "healthy"
        name = f"Healthy {crop.title()} Leaf (Colour Estimate)"
    elif la["brown"] >= la["yellow"]:
        key = "leaf_spot"
        name = "Possible Leaf Spot / Blight (Colour Estimate)"
    else:
        key = "yellowing"
        name = "Possible Yellowing / Chlorosis (Colour Estimate)"
    kb_entry = get_knowledge_entry(crop, key)
    return {
        "mode": "heuristic",
        "source": "symptom_check",
        "is_fallback": True,
        "key": key,
        "label": name,
        "healthy": key == "healthy",
        "confidence": 0.45,
        "confidence_label": "Symptom check + colour estimate",
        "severity": 0.0 if key == "healthy" else sev,
        "top3": [],
        "diagnosis_list": [],
        "kb_entry": kb_entry,
        "questions": questions,
        "crop_mismatch": False,
        "fallback_notice": FALLBACK_LABEL,
        "fallback_reason": reason,
        "disease_info": get_disease_record(crop, key),
    }


def analyze(img: Image.Image, crop: str, answers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Run trained CNN when available & crop-supported; otherwise guided symptom check + colour estimate."""
    la = lesion_analysis(img)
    if la is None:
        return {"error": "no_leaf"}

    cnn = _load_cnn()
    if cnn is None:
        return _heuristic_fallback(la, crop, "Trained CNN model files not found.", answers=answers)

    model, classes, cfg = cnn
    card = cfg.get("model_card") or {}
    card_crops = card.get("crops_supported")
    crop_indices = [i for i, cls in enumerate(classes) if _label_matches_crop(cls, crop)]
    if not crop_indices or (isinstance(card_crops, list) and crop not in card_crops):
        return _heuristic_fallback(la, crop, f"Loaded CNN model does not include {crop}.", answers=answers)

    input_size = tuple(cfg.get("input_size", [224, 224]))
    threshold = float(cfg.get("confidence_threshold", 0.60))

    arr = _preprocess_for_cnn(img, input_size)
    probs = model.predict(arr, verbose=0)[0]
    crop_order = sorted(crop_indices, key=lambda i: float(probs[i]), reverse=True)[:3]
    top = [{"label": classes[i], "p": float(probs[i])} for i in crop_order]
    label = classes[crop_order[0]]
    conf = float(probs[crop_order[0]])

    if conf < threshold:
        return {
            "mode": "uncertain",
            "source": "ai_model",
            "is_fallback": False,
            "key": None,
            "label": None,
            "confidence": conf,
            "severity": None,
            "top3": top,
            "diagnosis_list": [],
            "questions": get_crop_questions(crop),
            "crop_mismatch": False,
            "model_version": cfg.get("model_version", "mobilenetv2"),
            "message": UNCERTAIN_MSG,
        }

    dkey = disease_key(label)
    kb_entry = get_knowledge_entry(crop, dkey)
    diag_list = [
        {
            "disease_key": disease_key(t["label"]),
            "name_en": ("Healthy: " if disease_key(t["label"]) == "healthy" else "Likely: ") + get_knowledge_entry(crop, disease_key(t["label"]))["name_en"],
            "name_kn": get_knowledge_entry(crop, disease_key(t["label"])).get("name_kn", ""),
            "confidence": round(t["p"], 3),
            "why": f"AI model probability {round(t['p'] * 100)}%",
            "kb_entry": get_knowledge_entry(crop, disease_key(t["label"])),
        }
        for t in top
    ]
    return {
        "mode": "cnn",
        "source": "ai_model",
        "is_fallback": False,
        "key": dkey,
        "label": label,
        "healthy": dkey == "healthy",
        "confidence": conf,
        "confidence_label": "AI model",
        "severity": None,
        "top3": top,
        "diagnosis_list": diag_list,
        "kb_entry": kb_entry,
        "questions": [],
        "crop_mismatch": False,
        "model_version": cfg.get("model_version", "mobilenetv2"),
        "disease_info": get_disease_record(crop, dkey),
    }
