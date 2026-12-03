"""Soil-analyzer workflow (framework-independent so it can be tested without FastAPI)."""
import base64
import binascii

from . import analysis, extract, recommend, storage
from .climate import climate_for
from .reference import DISTRICTS, IRRIGATION, PARAMS, SEASONS, SOIL_TYPES

MAX_B64_CHARS = 14_500_000


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


def meta():
    return dict(
        params={k: dict(label=v["label"], unit=v["unit"], units=v["units"], group=v["group"], lo=v["lo"], hi=v["hi"]) for k, v in PARAMS.items()},
        states=["Karnataka", "Other state"],
        districts=sorted(DISTRICTS),
        seasons={k: v["label"] for k, v in SEASONS.items()},
        irrigation=IRRIGATION, soil_types=SOIL_TYPES,
        allowed_files=["pdf", "jpg", "jpeg", "png"], max_mb=extract.MAX_BYTES // (1024 * 1024),
        ocr=dict(zip(("available", "detail"), extract.ocr_status())),
    )


def _load(rid, token):
    rec = storage.get_store().get(rid)
    if rec is None:
        raise NotFound("Report not found (it may have been deleted or expired).")
    if not storage.check_token(rec, token):
        raise Forbidden("Access denied.")
    return rec


def _public_extraction(parsed):
    params = {}
    for k, e in parsed["params"].items():
        params[k] = dict(status=e["status"], value=e["raw_value"], unit=e["raw_unit"], basis=e.get("basis"),
                         unit_assumed=e["unit_assumed"], confidence=e["confidence"], source=e["source"], notes=e["notes"])
    return dict(params=params, methods=parsed["methods"], soil_type_hint=parsed["soil_type_hint"], warnings=parsed["warnings"],
                engine=parsed["engine"], pages=parsed["pages"], ocr_used=parsed["ocr_used"], found_count=parsed["found_count"],
                extras={k: dict(value=e["raw_value"], unit=e["raw_unit"]) for k, e in parsed["extras"].items()})


def upload(filename, content_b64):
    """Validate, store the ORIGINAL file, extract. Returns dict for the client.
    On unreadable/invalid documents the file is not kept; ReportError carries a code the UI uses to offer manual entry."""
    if not content_b64 or len(content_b64) > MAX_B64_CHARS:
        raise extract.ReportError("The file is empty or larger than the %d MB limit." % (extract.MAX_BYTES // (1024 * 1024)))
    try:
        data = base64.b64decode(content_b64.split(",", 1)[-1], validate=False)
    except (binascii.Error, ValueError):
        raise extract.ReportError("The upload was corrupted. Please try again.")
    parsed = extract.extract_report(filename, data)          # raises ReportError (nothing stored)
    rec, token = storage.get_store().create(filename, data, parsed["kind"])
    rec["extraction"] = _public_extraction(parsed)
    rec["methods"] = parsed["methods"]
    storage.get_store().save(rec["id"], rec)
    return dict(report_id=rec["id"], token=token, filename=rec["filename"], kind=rec["kind"], sha256=rec["sha256"],
                extraction=rec["extraction"])


def start_manual():
    rec, token = storage.get_store().create(None, None, None)
    rec["extraction"] = dict(params={}, methods=[], soil_type_hint=None, warnings=[], engine="manual entry", pages=0, ocr_used=False, found_count=0, extras={})
    rec["methods"] = []
    storage.get_store().save(rec["id"], rec)
    return dict(report_id=rec["id"], token=token, filename=None, kind=None, sha256=None, extraction=rec["extraction"])


def analyze(rid, token, entries, soil_type=None, irrigation=None):
    rec = _load(rid, token)
    values, norm = analysis.normalize_entries(entries or {})
    if len(values) < 2:
        raise ValueError("Please provide at least two valid soil values (for example pH and organic carbon) to continue.")
    ratings = analysis.classify(values, rec.get("methods"))
    summary = analysis.summarize(ratings)
    rec.update(entries=entries, values=values, normalized=norm, ratings=ratings, summary=summary)
    storage.get_store().save(rid, rec)
    invalid = {k: v["message"] for k, v in norm.items() if v["status"] == "invalid"}
    return dict(ratings=ratings, summary=summary, normalization={k: dict(status=v["status"], notes=v.get("notes", []), message=v.get("message")) for k, v in norm.items()},
                invalid=invalid, missing=[PARAMS[k]["label"] for k, v in norm.items() if v["status"] == "missing"],
                methods=rec.get("methods", []),
                method_note="Ratings depend on the laboratory method. If your lab used a different method from the reference shown, treat the class as indicative.")


def climate(state, district, season):
    c = climate_for(state, district, season)
    return dict(available=c is not None, climate=c)


def recommend_crops(rid, token, location):
    rec = _load(rid, token)
    if "values" not in rec:
        raise ValueError("Please verify and analyse the soil values first.")
    loc = recommend.validate_location(location)
    res = recommend.recommend(rec["values"], rec["ratings"], loc)
    res["improvements"] = analysis.improvements(rec["ratings"], loc["soil_type"], loc["irrigation"])
    res["location"] = {k: loc[k] for k in ("state", "district", "taluk", "village", "area_acres", "irrigation", "season", "soil_type")}
    rec.update(location=res["location"], recommendation=res)
    storage.get_store().save(rid, rec)
    return res


def original(rid, token):
    rec = _load(rid, token)
    data = storage.get_store().original(rid)
    if data is None:
        raise NotFound("No original file was stored for this report (manual entry).")
    return data, rec["mime"], rec["filename"]


def delete(rid, token):
    _load(rid, token)
    return storage.get_store().delete(rid)


def report_pdf(rid, token):
    from . import report
    rec = _load(rid, token)
    if "recommendation" not in rec:
        raise ValueError("Run the crop recommendation first.")
    return report.build_pdf(rec)
