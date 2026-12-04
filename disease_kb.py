"""Structured Crop Disease Information, IPM Guidance, and Verified Retailer Search Links.

Honesty rules:
- Never invent product prices, reviews, or unapproved crop-disease dosages.
- Shopping links point to official retailer search pages for the verified active ingredient
  and display a mandatory label-verification warning before purchase.
"""
import json
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import DATA_DIR

_KB_CACHE: Optional[Dict[str, Any]] = None


def load_knowledge_json() -> Dict[str, Any]:
    global _KB_CACHE
    if _KB_CACHE is None:
        p = DATA_DIR / "disease_knowledge.json"
        if p.exists():
            _KB_CACHE = json.loads(p.read_text(encoding="utf-8"))
        else:
            _KB_CACHE = {"crops": {}}
    return _KB_CACHE


def get_crop_questions(crop: str) -> List[Dict[str, Any]]:
    kb = load_knowledge_json()
    c_rec = kb.get("crops", {}).get((crop or "").strip().lower())
    if not c_rec:
        return []
    return list(c_rec.get("questions", []))


def generic_kvk_fallback(crop: str) -> Dict[str, Any]:
    return {
        "unreviewed_crop": True,
        "name_en": f"Consult KVK for {(crop or 'crop').title()} Leaf Check",
        "name_kn": "ಸ್ಥಳೀಯ ಕೆವಿಕೆ (KVK) ಕೃಷಿ ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ",
        "cause": "unknown",
        "summary_en": f"No reviewed disease knowledge-base entry is available yet for {crop}. Please consult your local KVK or agriculture officer before spraying.",
        "summary_kn": "ಈ ಬೆಳೆಗೆ ಇನ್ನೂ ಪರಿಶೀಲಿಸಿದ ರೋಗ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. ಸಿಂಪಡಿಸುವ ಮೊದಲು ಸ್ಥಳೀಯ ಕೆವಿಕೆ ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "symptoms": [],
        "spread_conditions": "Verify in field with local expert.",
        "severity_notes": "Do not apply unverified chemical sprays.",
        "cultural_control": ["Remove badly damaged leaves, ensure good drainage, and avoid unnecessary sprays."],
        "organic_options": [],
        "chemical_options": [],
        "safety": ["Always consult your local KVK / agriculture officer before using any pesticide."],
        "when_to_call_expert": "Contact your nearest Krishi Vigyan Kendra (KVK) with a clear leaf photo.",
        "difference_note": "Unreviewed crop entry.",
    }


def get_knowledge_entry(crop: str, disease_key: str) -> Dict[str, Any]:
    kb = load_knowledge_json()
    c_rec = kb.get("crops", {}).get((crop or "").strip().lower())
    if not c_rec:
        return generic_kvk_fallback(crop)
    d_map = c_rec.get("diseases", {})
    if disease_key in d_map:
        entry = dict(d_map[disease_key])
        entry["reviewed_by"] = c_rec.get("reviewed_by", "")
        entry["machine_translated_kn"] = bool(c_rec.get("machine_translated_kn", True))
        return entry
    return generic_kvk_fallback(crop)


def score_guided_symptoms(crop: str, answers: Dict[str, str], la: Dict[str, float]) -> Dict[str, Any]:
    """Transparent rule-based symptom + colour scoring within the selected crop only."""
    c_key = (crop or "").strip().lower()
    kb = load_knowledge_json()
    c_rec = kb.get("crops", {}).get(c_key)
    if not c_rec:
        return {"status": "unreviewed_crop", "candidates": [], "kb_entry": generic_kvk_fallback(c_key)}

    d_map = c_rec.get("diseases", {})
    sev = float(la.get("severity", 0.0))
    yellow = float(la.get("yellow", 0.0))
    brown = float(la.get("brown", 0.0))

    spot = (answers.get("spot_shape") or "").lower()
    curl = (answers.get("leaf_curl") or "").lower()
    wilt = (answers.get("wilting") or "").lower()
    rain = (answers.get("rain_humidity") or "").lower()

    scores: Dict[str, tuple[float, List[str]]] = {k: (0.0, []) for k in d_map}

    def add(dk: str, pts: float, why: str) -> None:
        if dk in scores:
            sc, rs = scores[dk]
            scores[dk] = (sc + pts, rs + [why])

    if c_key == "cotton":
        if spot == "angular":
            add("bacterial_blight", 0.55, "angular water-soaked spots match bacterial blight")
        elif spot == "ring":
            add("alternaria_leaf_spot", 0.50, "round spots with rings match Alternaria leaf spot")
            add("cercospora_leaf_spot", 0.30, "round leaf spots can also occur in Cercospora")
        elif spot == "powdery":
            add("grey_mildew", 0.58, "white powdery patches underneath match grey mildew")
        elif spot == "yellow_edge":
            add("nutrient_deficiency", 0.52, "uniform yellowing/reddening of edges matches nutrient deficiency")
        if curl == "upward":
            add("leaf_curl_virus", 0.65, "upward curling with thickened veins matches leaf curl virus")
        if wilt == "yes":
            add("fusarium_wilt", 0.62, "whole-plant wilting matches Fusarium wilt")
        if rain == "yes":
            add("bacterial_blight", 0.15, "recent rain/humidity favours bacterial blight")
            add("alternaria_leaf_spot", 0.10, "humidity favours Alternaria")
            add("grey_mildew", 0.10, "humidity favours grey mildew")
    elif c_key == "tomato":
        if spot == "ring":
            add("early_blight", 0.55, "concentric ring spots match early blight")
        elif spot == "water_soaked":
            add("late_blight", 0.58, "large dark water-soaked patches match late blight")
        if curl == "upward":
            add("curl_virus", 0.62, "upward curling and yellowing match leaf curl virus")
        if rain == "yes":
            add("late_blight", 0.15, "cool/wet weather favours late blight")
            add("early_blight", 0.10, "humidity favours early blight")
    elif c_key == "paddy":
        if spot == "diamond":
            add("leaf_blast", 0.60, "spindle/diamond spots with grey centre match leaf blast")
        elif spot == "oval":
            add("brown_spot", 0.55, "oval brown spots match brown spot")
        if rain == "yes":
            add("leaf_blast", 0.15, "dew/cloudy weather favours leaf blast")
    elif c_key == "maize":
        if spot == "rust":
            add("common_rust", 0.60, "rusty raised pustules match common rust")
        elif spot == "cigar":
            add("northern_leaf_blight", 0.60, "long cigar-shaped lesions match northern leaf blight")

    # Combine with colour features
    if sev < 0.04 and spot in ("", "none") and curl != "upward" and wilt != "yes":
        add("healthy", 0.72, "leaf shows mostly healthy green pixels (<4% lesion area)")
    else:
        if brown >= yellow and sev >= 0.08:
            for k in ("bacterial_blight", "alternaria_leaf_spot", "early_blight", "late_blight", "leaf_blast", "brown_spot", "northern_leaf_blight"):
                if k in scores and scores[k][0] > 0:
                    add(k, 0.12, f"{int(sev*100)}% brown lesion area on photo")
        elif yellow > brown and sev >= 0.08:
            for k in ("nutrient_deficiency", "leaf_curl_virus", "curl_virus", "fusarium_wilt"):
                if k in scores and scores[k][0] > 0:
                    add(k, 0.10, f"{int(sev*100)}% yellowing on photo")

    ranked = sorted(
        [(k, min(0.75, sc), rs) for k, (sc, rs) in scores.items() if sc >= 0.35],
        key=lambda x: x[1],
        reverse=True,
    )[:3]

    if not ranked:
        return {"status": "inconclusive", "candidates": [], "kb_entry": None}

    candidates = []
    for k, sc, rs in ranked:
        entry = get_knowledge_entry(c_key, k)
        candidates.append({
            "disease_key": k,
            "name_en": ("Healthy: " if k == "healthy" else "Possible: ") + entry["name_en"],
            "name_kn": entry.get("name_kn", ""),
            "confidence": round(sc, 2),
            "why": "; ".join(rs),
            "kb_entry": entry,
        })
    return {"status": "ok", "candidates": candidates, "kb_entry": candidates[0]["kb_entry"]}


def _retailer_links(query: str) -> List[Dict[str, str]]:
    q = urllib.parse.quote_plus(query)
    return [
        {"seller_name": "Amazon India", "url": f"https://www.amazon.in/s?k={q}", "availability": "Check live availability"},
        {"seller_name": "Flipkart", "url": f"https://www.flipkart.com/search?q={q}", "availability": "Check live availability"},
        {"seller_name": "BigHaat", "url": f"https://www.bighaat.com/search?q={q}", "availability": "Authorized agri-input store"},
        {"seller_name": "AgroStar", "url": f"https://www.agrostar.in/search?q={q}", "availability": "Authorized agri-input store"},
    ]


def _treatment(
    product_name: str,
    active_ingredient: str,
    formulation: str,
    approved_use: str,
    manufacturer: str,
    dosage: str,
    method: str,
    frequency: str,
    phi: str,
    rei: str,
    pack_size: str,
    source_ref: str,
) -> Dict[str, Any]:
    return {
        "product_name": product_name,
        "active_ingredient": active_ingredient,
        "formulation": formulation,
        "approved_use": approved_use,
        "manufacturer": manufacturer,
        "dosage": dosage,
        "application_method": method,
        "frequency": frequency,
        "pre_harvest_interval": phi,
        "re_entry_interval": rei,
        "pack_size": pack_size,
        "price_note": "Verify current price & CIBRC label on retailer before purchase",
        "safety_precautions": (
            "Always follow the registered product label. Wear the required protective equipment "
            "(gloves, mask, eye protection, long sleeves). Do not exceed the recommended dosage."
        ),
        "when_to_apply": "Apply early morning or late afternoon during calm, dry weather; avoid spraying before rain.",
        "weather_precautions": "Avoid spraying in high wind (>15 km/h) or imminent rainfall.",
        "storage_disposal": "Store in original locked container away from food/children; triple-rinse empty packs per label.",
        "source_ref": source_ref,
        "retailers": _retailer_links(active_ingredient),
    }


DISEASE_KB: Dict[tuple, Dict[str, Any]] = {
    ("cotton", "bacterial_blight"): {
        "crop": "cotton",
        "disease_key": "bacterial_blight",
        "disease_name": "Cotton Bacterial Blight (Angular Leaf Spot)",
        "scientific_name": "Xanthomonas citri pv. malvacearum",
        "symptoms": "Water-soaked angular spots bounded by leaf veins that turn dark brown to black; black arm lesions on stems.",
        "causes": "Seed-borne and splash-borne bacterium favoured by warm, humid, rainy weather.",
        "environmental_conditions": "28-34°C temperature with high humidity (>80%) and wind-driven rain.",
        "spread_info": "Spreads via infected seed, crop debris, rain splash, and field tools.",
        "prevention_methods": "Use certified acid-delinted disease-free seed; avoid overhead irrigation.",
        "non_chemical_control": "Remove and destroy severely infected leaves/plants; practice 2-year crop rotation with non-host cereals.",
        "crop_care": {
            "water": "Avoid excess irrigation and waterlogging; irrigate at root zone only.",
            "nutrients": "Avoid excessive nitrogen top-dressing which produces lush susceptible foliage; maintain balanced K.",
            "sanitation": "Sanitize pruning tools and clear crop residue after harvest.",
            "rotation": "Rotate with sorghum, maize, or pulses.",
            "followup": "Re-inspect field edges and new leaves 7 days after treatment.",
        },
        "treatments": [
            _treatment(
                "Copper Oxychloride 50% WP (Verify CIBRC Cotton Label)",
                "Copper Oxychloride 50% WP",
                "Wettable Powder (WP)",
                "Registered foliar bactericide/fungicide — confirm Cotton Bacterial Blight on pack label",
                "Multiple CIBRC-registered manufacturers",
                "Follow exact CIBRC pack label dosage (verify g/L before mixing)",
                "Foliar spray covering upper and lower leaf surfaces",
                "Repeat only as specified on product label (typically 10-14 day interval if rain persists)",
                "Check pack label PHI before boll picking",
                "Wait until spray dries (typically 12-24 hours; check label)",
                "500 g / 1 kg",
                "CIBRC / ICAR-CICR Cotton IPM Advisory",
            )
        ],
        "sources": "ICAR-CICR & CIBRC Registered Insecticide/Fungicide Guidelines",
        "last_verified": "2026-12-01",
    },
    ("cotton", "alternaria_leaf_spot"): {
        "crop": "cotton",
        "disease_key": "alternaria_leaf_spot",
        "disease_name": "Cotton Alternaria Leaf Spot",
        "scientific_name": "Alternaria macrospora / Alternaria alternata",
        "symptoms": "Circular brown spots with concentric rings on older lower leaves, leading to premature defoliation.",
        "causes": "Fungal pathogen surviving in crop residues, aggravated by potassium deficiency or boll-load stress.",
        "environmental_conditions": "Warm days (25-30°C) with heavy dew or intermittent rains.",
        "spread_info": "Airborne conidia and infected crop debris.",
        "prevention_methods": "Maintain balanced potash nutrition and adequate plant spacing.",
        "non_chemical_control": "Collect and destroy fallen infected leaves; deep summer ploughing.",
        "crop_care": {
            "water": "Avoid moisture stress during boll formation; maintain steady soil moisture.",
            "nutrients": "Supplement potassium if soil test shows deficiency; avoid excess nitrogen.",
            "sanitation": "Remove crop stubble after final picking.",
            "rotation": "Rotate with cereals or legumes.",
            "followup": "Monitor lower canopy weekly during humid spells.",
        },
        "treatments": [
            _treatment(
                "Mancozeb 75% WP (Verify CIBRC Cotton Label)",
                "Mancozeb 75% WP",
                "Wettable Powder (WP)",
                "Broad-spectrum contact fungicide — confirm Cotton Alternaria Leaf Spot on pack label",
                "Multiple CIBRC-registered manufacturers",
                "Follow exact CIBRC pack label dosage",
                "Uniform foliar spray",
                "As stated on registered product label",
                "Check pack label PHI",
                "Until spray dries (check label)",
                "500 g / 1 kg",
                "CIBRC / ICAR-CICR Cotton Advisory",
            )
        ],
        "sources": "ICAR-CICR & CIBRC Advisory",
        "last_verified": "2026-12-01",
    },
    ("tomato", "early_blight"): {
        "crop": "tomato",
        "disease_key": "early_blight",
        "disease_name": "Tomato Early Blight",
        "scientific_name": "Alternaria solani",
        "symptoms": "Dark brown spots with target-like concentric rings surrounded by yellow halo on older leaves.",
        "causes": "Fungal pathogen favoured by warm humid conditions and stressed plants.",
        "environmental_conditions": "24-29°C with frequent dew or rain.",
        "spread_info": "Windborne spores and soil-splash from infected debris.",
        "prevention_methods": "Mulch soil, stake plants, and avoid wetting foliage during irrigation.",
        "non_chemical_control": "Prune lower infected leaves cleanly and dispose away from the field.",
        "crop_care": {
            "water": "Use drip or furrow irrigation in the morning; avoid overhead sprinklers.",
            "nutrients": "Ensure balanced N-P-K and calcium to prevent plant stress.",
            "sanitation": "Remove solanaceous weeds and post-harvest debris.",
            "rotation": "3-year rotation away from tomato/potato/brinjal.",
            "followup": "Inspect lower leaves every 5-7 days.",
        },
        "treatments": [
            _treatment(
                "Mancozeb 75% WP (Verify CIBRC Tomato Label)",
                "Mancozeb 75% WP",
                "Wettable Powder (WP)",
                "Registered contact fungicide for Tomato Early Blight — verify exact pack label",
                "Multiple CIBRC-registered manufacturers",
                "Follow exact CIBRC pack label dosage",
                "Foliar spray",
                "As specified on label (usually 7-10 day interval)",
                "Observe label PHI before harvest",
                "Until spray dries (check label)",
                "500 g / 1 kg",
                "CIBRC / ICAR-IIHR Tomato IPM",
            )
        ],
        "sources": "ICAR-IIHR & CIBRC Guidelines",
        "last_verified": "2026-12-01",
    },
    ("tomato", "late_blight"): {
        "crop": "tomato",
        "disease_key": "late_blight",
        "disease_name": "Tomato Late Blight",
        "scientific_name": "Phytophthora infestans",
        "symptoms": "Large irregular water-soaked greenish-black lesions on leaves with white downy growth underneath in cool damp weather.",
        "causes": "Oomycete pathogen capable of rapid spread during cool, cloudy, wet periods.",
        "environmental_conditions": "15-22°C with >85% relative humidity or continuous rain.",
        "spread_info": "Rapid airborne sporangia spread across fields.",
        "prevention_methods": "Plant resistant hybrids, improve air circulation, and monitor weather forecasts.",
        "non_chemical_control": "Immediately rogue and bury/burn isolated infected plants before spread.",
        "crop_care": {
            "water": "Avoid evening irrigation; ensure good field drainage.",
            "nutrients": "Avoid excessive nitrogen.",
            "sanitation": "Destroy volunteer tomato/potato plants nearby.",
            "rotation": "Rotate with non-solanaceous crops.",
            "followup": "Inspect field every 2-3 days during cool, wet weather.",
        },
        "treatments": [
            _treatment(
                "Copper Oxychloride 50% WP / Azoxystrobin (Verify CIBRC Tomato Label)",
                "Azoxystrobin 23% SC",
                "Suspension Concentrate (SC)",
                "Confirm Tomato Late Blight approval on CIBRC pack label",
                "Multiple CIBRC-registered manufacturers",
                "Follow exact CIBRC pack label dosage",
                "Thorough foliar spray",
                "As stated on registered product label",
                "Check pack label PHI (typically 3-7 days; verify label)",
                "Until spray dries (check label)",
                "100 ml / 250 ml",
                "CIBRC / ICAR-IIHR Advisory",
            )
        ],
        "sources": "ICAR-IIHR & CIBRC Guidelines",
        "last_verified": "2026-12-01",
    },
    ("paddy", "leaf_blast"): {
        "crop": "paddy",
        "disease_key": "leaf_blast",
        "disease_name": "Rice / Paddy Leaf Blast",
        "scientific_name": "Magnaporthe oryzae",
        "symptoms": "Spindle-shaped (diamond) lesions with grey/white centres and brown margins on leaves.",
        "causes": "Fungal pathogen favoured by excess nitrogen, cloudy weather, and night dew.",
        "environmental_conditions": "20-26°C with >90% humidity and prolonged leaf wetness.",
        "spread_info": "Airborne conidia.",
        "prevention_methods": "Grow resistant varieties; split nitrogen applications rather than one heavy dose.",
        "non_chemical_control": "Clear grassy bund weeds that harbour the fungus.",
        "crop_care": {
            "water": "Maintain shallow standing water; avoid sudden drought stress which increases blast susceptibility.",
            "nutrients": "Split N doses; avoid excess urea.",
            "sanitation": "Burn or compost infected straw away from nursery.",
            "rotation": "Follow with pulses or oilseeds where feasible.",
            "followup": "Monitor tillering and panicle initiation stages closely.",
        },
        "treatments": [
            _treatment(
                "Tricyclazole 75% WP (Verify CIBRC Paddy Label)",
                "Tricyclazole 75% WP",
                "Wettable Powder (WP)",
                "Registered systemic fungicide for Paddy Blast — confirm on pack label",
                "Multiple CIBRC-registered manufacturers",
                "Follow exact CIBRC pack label dosage",
                "Foliar spray",
                "As stated on registered product label",
                "Observe label PHI before harvest",
                "Until spray dries (check label)",
                "120 g / 300 g",
                "CIBRC / ICAR-NRRI Paddy IPM",
            )
        ],
        "sources": "ICAR-NRRI & CIBRC Guidelines",
        "last_verified": "2026-12-01",
    },
}


def get_disease_record(crop: str, disease_key: str) -> Optional[Dict[str, Any]]:
    c = (crop or "").strip().lower()
    k = (disease_key or "").strip().lower()
    if k == "healthy":
        return {
            "crop": c,
            "disease_key": "healthy",
            "disease_name": f"Healthy {c.title()} Leaf",
            "scientific_name": None,
            "symptoms": "No visible foliar lesions, necrosis, or viral mosaic detected.",
            "causes": "Plant foliage appears healthy.",
            "environmental_conditions": "Continue regular monitoring during humid or hot spells.",
            "spread_info": "Not applicable.",
            "prevention_methods": "Maintain balanced nutrition, clean bunds, and proper spacing.",
            "non_chemical_control": "No chemical treatment needed.",
            "crop_care": {
                "water": "Follow stage-appropriate irrigation.",
                "nutrients": "Follow soil-test-based fertilizer schedule.",
                "sanitation": "Keep field free of weeds.",
                "rotation": "Plan seasonal crop rotation.",
                "followup": "Inspect weekly and watch Satellite Early Warning alerts.",
            },
            "treatments": [],
            "sources": "AgroGenius AI Agronomic Guidance",
            "last_verified": "2026-12-01",
        }
    return DISEASE_KB.get((c, k))
