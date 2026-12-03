"""Layout-tolerant parser: raw report text -> soil parameters.

Never invents values. Every parameter found carries its source line, unit (explicit or
assumed), a confidence label and notes. The farmer verifies everything afterwards.
"""
import re

from .reference import PARAMS
from .units import convert, default_unit, find_unit, validate

_I = re.I
# ---- label aliases (order matters little; all are tried) ----
ALIASES = {
    "ph": [r"soil\s+reaction", r"(?<![a-z])p\s?\.?\s?h(?![a-z])"],
    "n": [r"available\s+(?:soil\s+)?nitrogen", r"avail\.?\s*nitrogen", r"avail\.?\s*n(?![a-z])", r"nitrogen(?:\s*\(\s*n\s*\))?", r"\bkmno4[\s\-]*n\b"],
    "p": [r"available\s+(?:soil\s+)?phosph\w+", r"avail\.?\s*phosph\w+", r"avail\.?\s*p(?![a-z])", r"olsen[\s\-]*p(?![a-z])", r"phosph\w+(?:\s*\(\s*p(?:2\s*o\s*5)?\s*\))?", r"p\s*2\s*o\s*5"],
    "k": [r"available\s+(?:soil\s+)?potas+ium", r"avail\.?\s*potas+ium", r"avail\.?\s*k(?![a-z])", r"potas+ium(?:\s*\(\s*k(?:\s*2\s*o)?\s*\))?", r"k\s*2\s*o(?![a-z])", r"exchangeable\s+k(?![a-z])"],
    "oc": [r"organic\s+carbon", r"org\.?\s*carbon", r"(?<![a-z])o\s?\.?\s?c(?![a-z])"],
    "ec": [r"electrical\s+conductivity", r"elect\.?\s*conductivity", r"(?<![a-z])e\s?\.?\s?c(?![a-z])", r"soluble\s+salts?"],
    "s": [r"available\s+sul(?:ph|f)ur", r"sul(?:ph|f)ur(?:\s*\(\s*s\s*\))?"],
    "zn": [r"available\s+zinc", r"zinc(?:\s*\(\s*zn\s*\))?", r"(?<![a-z])zn(?![a-z])"],
    "fe": [r"available\s+iron", r"iron(?:\s*\(\s*fe\s*\))?", r"(?<![a-z])fe(?![a-z])"],
    "cu": [r"available\s+copper", r"copper(?:\s*\(\s*cu\s*\))?", r"(?<![a-z])cu(?![a-z])"],
    "mn": [r"available\s+manganese", r"manganese(?:\s*\(\s*mn\s*\))?", r"(?<![a-z])mn(?![a-z])"],
    "b": [r"available\s+boron", r"boron(?:\s*\(\s*b\s*\))?", r"(?<![a-z])b\s*\(\s*(?:ppm|mg)"],
    "n_total": [r"total\s+(?:soil\s+)?nitrogen", r"total\s+n(?![a-z])"],
    "om": [r"organic\s+matter", r"(?<![a-z])o\s?\.?\s?m(?![a-z])"],
}
# "SYMBOL : value" forms (several per line, e.g. "N: 245 kg/ha, P: 18 kg/ha")
SYMBOLS = {"n": r"(?<![a-z])N", "p": r"(?<![a-z])P", "k": r"(?<![a-z])K", "s": r"(?<![a-z])S",
           "zn": r"(?<![a-z])Zn", "fe": r"(?<![a-z])Fe", "cu": r"(?<![a-z])Cu", "mn": r"(?<![a-z])Mn",
           "b": r"(?<![a-z])B", "oc": r"(?<![a-z])OC", "ec": r"(?<![a-z])EC"}
SYMBOL_RX = {k: re.compile(v + r"\s*[:=]\s*(?P<num>[<>]?\s*\d+(?:\.\d+)?)(?P<tail>[^,;|]{0,24})", re.I if k not in ("n", "p", "k", "s", "b") else 0)
             for k, v in SYMBOLS.items()}

NUM_RX = re.compile(r"(?<![\w.])[<>]?\s?\d+(?:\.\d+)?")
BDL_RX = re.compile(r"\b(?:bdl|nd|nil|trace|not\s+detected|below\s+detection)\b", _I)
BRACKET_RX = re.compile(r"\([^)]*\)|\[[^\]]*\]")
RATIO_RX = re.compile(r"\b\d+\s*:\s*\d+(?:\.\d+)?\b")
METHODS = {
    "olsen": "Olsen (P)", "bray": "Bray (P)", "mehlich": "Mehlich", "walkley": "Walkley-Black (OC)",
    "kjeldahl": "Kjeldahl (N)", "permanganate": "Alkaline permanganate (N)", "dtpa": "DTPA (micronutrients)",
    "ammonium acetate": "Ammonium acetate (K)", "cacl2": "CaCl2 (S)", "hot water": "Hot water (B)",
    "1:2": "EC/pH in 1:2 extract", "1:2.5": "pH in 1:2.5 extract",
}
SOIL_WORDS = ["soil", "ph", "nitrogen", "phosph", "potass", "organic carbon", "conductivity", "micronutrient",
              "laborator", "sample", "kg/ha", "ppm", "fertility", "zinc", "sulphur", "sulfur", "nutrient"]
SOIL_TYPE_RX = re.compile(r"soil\s*type\s*[:\-]?\s*([A-Za-z ]{3,40})", _I)
SOIL_TYPE_MAP = [("black", "black"), ("regur", "black"), ("red", "red"), ("laterit", "laterite"),
                 ("alluvi", "alluvial"), ("sand", "sandy"), ("loam", "loamy"), ("clay", "black")]


def normalize_text(text):
    t = text.replace("\u00a0", " ").replace("–", "-").replace("—", "-").replace("−", "-")
    t = t.replace("₂", "2").replace("₅", "5").replace("µ", "u").replace("μ", "u")
    t = re.sub(r"(\d),(\d{3})(?!\d)", r"\1\2", t)       # thousands separator
    t = re.sub(r"(\d),(\d{1,2})(?!\d)", r"\1.\2", t)    # decimal comma
    return t


def _first_number(seg):
    """First value-like number in seg, skipping dates/ranges. Returns (value_str, start, end) or None."""
    s = RATIO_RX.sub(" ", BRACKET_RX.sub(" ", seg))
    for m in NUM_RX.finditer(s):
        after = s[m.end(): m.end() + 3]
        if re.match(r"\s?[-/]\s?\d", after):     # first number of a range or date
            continue
        return m.group(0).replace(" ", ""), m.start(), m.end()
    return None


def _status_after(seg_raw):
    return BDL_RX.search(seg_raw) is not None


def _rank(c):
    return {"high": 3, "medium": 2, "low": 1}[c]


def _candidates(lines):
    cands = []
    for i, line in enumerate(lines):
        low = line.lower()
        for key, pats in ALIASES.items():
            for pat in pats:
                for m in re.finditer(pat, line, _I):
                    if key == "n" and re.search(r"total\s*$", low[max(0, m.start() - 8): m.start()]):
                        continue
                    seg = line[m.end():]
                    val = _first_number(seg)
                    same_line = True
                    src = line.strip()
                    if val is None and not _status_after(seg):
                        j = i + 1  # value cell split onto the next line: it must START with a number
                        if j < len(lines) and re.match(r"\s*[<>]?\s?\d", lines[j]):
                            v2 = _first_number(lines[j])
                            if v2:
                                val, seg, same_line, src = v2, lines[j], False, (line.strip() + " | " + lines[j].strip())
                    if val is None:
                        if _status_after(seg):
                            cands.append(dict(key=key, bdl=True, line=i, src=src, score=1, raw=None, unit=None, conf="low", via="label"))
                        continue
                    vstr, vs, ve = val
                    clean_seg = RATIO_RX.sub(" ", BRACKET_RX.sub(lambda mm: " " * len(mm.group(0)), seg))
                    unit = find_unit(seg[ve: ve + 18]) if same_line else find_unit(seg[ve: ve + 18])
                    unit_expl = unit is not None or key == "ph"
                    if not unit:
                        unit = find_unit(line[: m.end()] + " " + line[m.end():])
                        unit_expl = unit is not None or key == "ph"
                    raw = vstr
                    less_than = raw.startswith("<")
                    num = float(raw.lstrip("<>"))
                    score = 2 + (2 if same_line else 0) + (2 if unit_expl else 0) + (1 if m.start() < 45 else 0)
                    conf = "high" if (same_line and unit_expl) else ("medium" if same_line or unit_expl else "low")
                    cands.append(dict(key=key, line=i, src=src, score=score, raw=num, unit=unit, unit_explicit=unit_expl,
                                      conf=conf, less_than=less_than, via="label",
                                      oxide=bool(re.search(r"p\s*2\s*o\s*5|k\s*2\s*o", line[max(0, m.start() - 2): m.end() + 14], _I)),
                                      pos=m.start()))
        for key, rx in SYMBOL_RX.items():
            for m in rx.finditer(line):
                num = float(m.group("num").lstrip("<>").replace(" ", ""))
                tail = m.group("tail")
                unit = find_unit(tail)
                cands.append(dict(key=key, line=i, src=line.strip(), score=3 + (2 if unit else 0), raw=num, unit=unit,
                                  unit_explicit=unit is not None, conf="high" if unit else "medium",
                                  less_than=m.group("num").strip().startswith("<"), via="symbol",
                                  oxide=False, pos=m.start()))
    return cands


def parse_report(text):
    """Returns dict(params={key: entry}, extras={}, methods=[...], soil_type_hint=str|None, keywords=int, warnings=[...])."""
    text = normalize_text(text)
    lines = [l for l in text.splitlines() if l.strip()]
    cands = _candidates(lines)
    out, warnings, extras = {}, [], {}
    by_key = {}
    for c in cands:
        by_key.setdefault(c["key"], []).append(c)
    for key, cs in by_key.items():
        numeric = [c for c in cs if c.get("raw") is not None]
        if not numeric:
            if key in PARAMS and any(c.get("bdl") for c in cs):
                out[key] = dict(key=key, status="below_detection", raw_value=None, raw_unit=None, unit_assumed=False,
                                confidence="low", source=cs[0]["src"], notes=["Reported as not detected / trace / BDL"])
            continue
        # plausibility-aware pick
        def plaus(c):
            if key not in PARAMS:
                return True
            u = c["unit"] or default_unit(key)
            try:
                v, _ = convert(key, c["raw"], u, "oxide" if c.get("oxide") else None)
                return validate(key, v)
            except ValueError:
                return False
        ranked = sorted(numeric, key=lambda c: (plaus(c), c["score"], -c["line"]), reverse=True)
        best = ranked[0]
        distinct = {round(c["raw"], 3) for c in numeric if c["score"] >= best["score"] - 1}
        entry_notes = []
        if len(distinct) > 1:
            entry_notes.append("Several different values were found for this parameter - please check which is correct")
        unit = best["unit"]
        assumed = unit is None and key != "ph"
        if assumed:
            unit = default_unit(key) if key in PARAMS else ""
        conf = best["conf"]
        if assumed and key != "ph":
            conf = "low" if conf == "low" else "medium" if conf == "high" else "low"
            entry_notes.append(f"No unit found next to the value; assumed {unit or 'unitless'} - confirm the unit")
        if best.get("less_than"):
            entry_notes.append("Report shows a '<' (below limit) value; the number given is the detection limit")
        if key in ("p", "k") and best.get("oxide"):
            basis = "oxide"
        else:
            basis = None
        basis = "oxide" if (key in ("p", "k") and best.get("oxide")) else None
        raw_val = best["raw"]
        if key in PARAMS and float(raw_val).is_integer():
            try:
                base_v, _ = convert(key, raw_val, unit, "oxide" if basis == "oxide" else None)
                ok_now = validate(key, base_v)
            except ValueError:
                ok_now = True
            if not ok_now:
                fixes = []
                for div in (10, 100):
                    try:
                        v2, _ = convert(key, raw_val / div, unit, "oxide" if basis == "oxide" else None)
                        if validate(key, v2):
                            fixes.append(div)
                    except ValueError:
                        pass
                if len(fixes) == 1:
                    entry_notes.append(f"Value read as {raw_val:g} looked implausible; the decimal point may have been lost in scanning, "
                                       f"so {raw_val / fixes[0]:g} is suggested - please check against your report")
                    raw_val = raw_val / fixes[0]
                    conf = "low"
        entry = dict(key=key, status="found", raw_value=raw_val, raw_unit=unit, unit_assumed=assumed, basis=basis,
                     confidence=conf, source=best["src"][:160], notes=entry_notes)
        if key in PARAMS:
            out[key] = entry
        else:
            extras[key] = entry
    if "oc" not in out and "om" in extras and extras["om"].get("raw_value") is not None:
        om = dict(extras["om"])
        om.update(key="oc", basis="om", raw_unit="%", unit_assumed=False,
                  notes=om["notes"] + ["Report gives organic matter; converted to organic carbon (OM / 1.724)"],
                  confidence="medium" if om["confidence"] == "high" else "low")
        out["oc"] = om
    # total N is not available N
    if "n_total" in extras:
        warnings.append("Report gives TOTAL nitrogen, which cannot be compared with available-N ratings; available N was not assumed.")
    low = text.lower()
    methods = [v for k, v in METHODS.items() if k in low]
    hint = None
    m = SOIL_TYPE_RX.search(text)
    if m:
        frag = m.group(1).lower()
        for kw, st in SOIL_TYPE_MAP:
            if kw in frag:
                hint = st
                break
    return dict(params=out, extras=extras, methods=methods, soil_type_hint=hint,
                keywords=sum(1 for w in SOIL_WORDS if w in low), warnings=warnings)


def looks_like_soil_report(parsed):
    n_found = sum(1 for e in parsed["params"].values() if e["status"] == "found")
    return n_found >= 2 or (n_found >= 1 and parsed["keywords"] >= 4) or parsed["keywords"] >= 7 and n_found >= 1
