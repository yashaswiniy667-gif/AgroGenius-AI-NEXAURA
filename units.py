"""Unit detection and conversion to canonical units (see reference.PARAMS)."""
import re

from .reference import PARAMS

PPM_TO_KGHA = 2.24      # 15 cm furrow slice, ~2.24 million kg soil/ha
P2O5_TO_P = 0.4364
K2O_TO_K = 0.8301
OM_TO_OC = 1 / 1.724    # Van Bemmelen factor

UNIT_PATTERNS = [
    (r"kg\s*/?\s*(?:acre|ac)\b", "kg/acre"),
    (r"kg\s*/?\s*(?:ha|hectare)\b|kg\s*ha\s*-?\s*1", "kg/ha"),
    (r"lbs?\s*/?\s*(?:ac|acre)\b", "lb/ac"),
    (r"mg\s*/?\s*kg|mg\s*kg\s*-?\s*1|\bppm\b", "ppm"),
    (r"\bg\s*/\s*kg\b", "g/kg"),
    (r"\bd\s*s\s*/?\s*m\b|\bds\s*m\s*-?\s*1\b", "dS/m"),
    (r"\bm\s*s\s*/\s*cm\b|mmhos?\s*/?\s*cm|\bmho\b", "mS/cm"),
    (r"[uµμ]\s*s\s*/\s*cm|[uµμ]\s*mhos?", "uS/cm"),
    (r"\bm\s*s\s*/\s*m\b", "mS/m"),
    (r"%", "%"),
]
_COMPILED = [(re.compile(p, re.I), u) for p, u in UNIT_PATTERNS]


def find_unit(text):
    """First unit found in `text` (earliest position wins). Returns unit id or None."""
    best = None
    for rx, u in _COMPILED:
        m = rx.search(text)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), u)
    return best[1] if best else None


def default_unit(key):
    return PARAMS[key]["unit"] or ""


def convert(key, value, unit, basis=None):
    """Convert (value, unit[, basis]) to the canonical unit.

    basis: 'oxide' for P2O5/K2O values, 'om' for organic matter given as OC.
    Returns (canonical_value, notes list). Raises ValueError for impossible combinations.
    """
    notes = []
    unit = unit or default_unit(key)
    v = float(value)
    if key == "ph":
        return v, notes
    if key in ("n", "p", "k"):
        if unit == "kg/ha":
            pass
        elif unit == "ppm":
            v *= PPM_TO_KGHA; notes.append(f"converted from ppm assuming {PPM_TO_KGHA} kg/ha per ppm (15 cm depth)")
        elif unit == "kg/acre":
            v /= 0.4047; notes.append("converted from kg/acre")
        elif unit == "lb/ac":
            v *= 1.121; notes.append("converted from lb/acre")
        elif unit == "%":
            raise ValueError("percent is total content, not available nutrient")
        else:
            raise ValueError(f"unsupported unit '{unit}' for {key}")
        if key == "p" and basis == "oxide":
            v *= P2O5_TO_P; notes.append("converted from P2O5 to elemental P")
        if key == "k" and basis == "oxide":
            v *= K2O_TO_K; notes.append("converted from K2O to elemental K")
        return v, notes
    if key == "oc":
        if unit == "%":
            pass
        elif unit == "g/kg":
            v /= 10.0; notes.append("converted from g/kg")
        else:
            raise ValueError(f"unsupported unit '{unit}' for organic carbon")
        if basis == "om":
            v *= OM_TO_OC; notes.append("converted from organic matter to organic carbon (OM/1.724)")
        return v, notes
    if key == "ec":
        if unit in ("dS/m", "mS/cm"):
            pass
        elif unit == "uS/cm":
            v /= 1000.0; notes.append("converted from uS/cm")
        elif unit == "mS/m":
            v /= 100.0; notes.append("converted from mS/m")
        else:
            raise ValueError(f"unsupported unit '{unit}' for EC")
        return v, notes
    # micronutrients / sulphur
    if unit == "ppm":
        return v, notes
    if unit == "kg/ha":
        notes.append("converted from kg/ha to ppm"); return v / PPM_TO_KGHA, notes
    raise ValueError(f"unsupported unit '{unit}' for {key}")


def validate(key, canon_value):
    """True if the canonical value is physically plausible for this parameter."""
    p = PARAMS[key]
    return p["lo"] <= canon_value <= p["hi"]
