"""Neighbourhood Disease Early Warning Notifications & Optional FCM Push."""
import json
import logging
import os
import urllib.request
from typing import Any, Dict, List, Optional

from ..config import CROPS
from .db import SatelliteDB, haversine_m
from .risk import RISK_ORDER, distance_band

log = logging.getLogger("agrogenius.satellite.notifications")


class SmsChannel:
    """Placeholder SMS notification adapter."""

    def send(self, user_contact: Dict[str, Any], message: str) -> bool:
        # Requires Indian TRAI DLT entity/template registration and an SMS gateway
        # (e.g. Twilio, MSG91, or Textlocal) configured via SMS_API_KEY / SMS_SENDER_ID.
        raise NotImplementedError("SMS requires DLT registration and SMS gateway credentials.")


class WhatsAppChannel:
    """Placeholder WhatsApp Business notification adapter."""

    def send(self, user_contact: Dict[str, Any], message: str) -> bool:
        # Requires Meta WhatsApp Business Cloud API (WHATSAPP_TOKEN, WHATSAPP_PHONE_ID)
        # and pre-approved utility message templates for crop stress alerts.
        raise NotImplementedError("WhatsApp requires Meta-approved templates and Business API credentials.")


RISK_ADVICE = {
    "Watch": "Possible crop stress nearby — inspect your field within 2-3 days.",
    "Elevated": "Possible crop stress nearby — inspect now and photograph affected leaves.",
    "High": "Possible crop stress nearby — inspect today and contact your local KVK or agriculture officer.",
}


def send_fcm_push(fcm_token: str, title: str, body: str) -> bool:
    """Optional Firebase Cloud Messaging push sender (legacy HTTP or skipped if unconfigured)."""
    server_key = os.environ.get("FCM_SERVER_KEY")
    if not server_key or not fcm_token:
        return False
    try:
        payload = json.dumps({
            "to": fcm_token,
            "notification": {"title": title, "body": body},
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://fcm.googleapis.com/fcm/send",
            data=payload,
            headers={
                "Authorization": f"key={server_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception as exc:
        log.warning("FCM push failed: %s", exc)
        return False


def dispatch_neighbourhood_alerts(
    db: SatelliteDB,
    source_farm: Dict[str, Any],
    analysis: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Notify nearby registered farmers when Watch / Elevated / High stress is detected.

    Deduplicates per (user_id, target_farm_id, source_anomaly_id) and respects
    each user's configured radius, minimum risk threshold, and privacy preferences.
    """
    severity = analysis.get("severity", "Normal")
    if RISK_ORDER.get(severity, 0) < RISK_ORDER["Watch"]:
        return []

    source_prefs = db.get_prefs(source_farm["user_id"])
    if not source_prefs.get("share_anonymized_alerts", True):
        return []

    # Find all farms within max 5 km
    nearby = db.find_nearby_farms(
        source_farm["centroid_lat"],
        source_farm["centroid_lon"],
        5000,
        exclude_farm_id=source_farm["id"],
    )

    crop_label = CROPS.get(source_farm["crop"], {}).get("name", {}).get("en", source_farm["crop"])
    created: List[Dict[str, Any]] = []

    for target in nearby:
        uid = target["user_id"]
        prefs = db.get_prefs(uid)
        if not prefs.get("in_app_enabled", True):
            continue
        if target["distance_m"] > prefs.get("radius_m", 3000):
            continue
        if RISK_ORDER.get(severity, 0) < RISK_ORDER.get(prefs.get("min_risk_level", "Watch"), 1):
            continue

        dist_band = distance_band(target["distance_m"])
        obs_summary = (
            f"Possible crop stress (vegetation-health decline, NDVI -{analysis['ndvi_drop']:.2f})"
            if analysis.get("ndvi_drop", 0) >= 0.06
            else "Possible crop stress signal detected nearby"
        )
        rec_action = RISK_ADVICE.get(
            severity,
            "Possible crop stress — inspect your crop for symptoms and upload a leaf photo for AI-assisted assessment.",
        )
        title = "AgroGenius AI Crop Alert"
        message = (
            f"Possible crop stress has been detected in nearby agricultural fields.\n\n"
            f"Distance: {dist_band}\n"
            f"Risk: {severity}\n"
            f"Crop: {crop_label}\n"
            f"Observation: {obs_summary}\n\n"
            f"Recommended action:\n{rec_action}"
        )

        rec = db.create_notification({
            "user_id": uid,
            "target_farm_id": target["id"],
            "source_anomaly_id": analysis["anomaly_id"],
            "title": title,
            "message": message,
            "risk_level": severity,
            "affected_crop": crop_label,
            "approx_distance_m": int(target["distance_m"]),
            "observation_summary": obs_summary,
            "recommended_action": rec_action,
            "field_name": target.get("name"),
            "farmer_name": target.get("farmer_name"),
            "village": target.get("village"),
            "taluka": target.get("taluka"),
            "district": target.get("district"),
            "crop_key": target.get("crop"),
            "ndvi_drop": analysis.get("ndvi_drop"),
            "acquired_date": analysis.get("acquisition_date"),
            "affected_area_acres": target.get("area_acres"),
            "affected_pct": None,
            "possible_cause": obs_summary,
            "data_source": analysis.get("data_source", "simulated_demo"),
        })
        if rec:
            created.append(rec)
            if prefs.get("push_enabled") and prefs.get("fcm_token"):
                send_fcm_push(prefs["fcm_token"], title, f"{severity} risk ({dist_band}) - {crop_label}")

    return created


def dispatch_own_field_alert(
    db: SatelliteDB,
    farm: Dict[str, Any],
    analysis: Dict[str, Any],
    zone_summary: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Notify the field owner when zone-level stress (Watch/Elevated/High) is detected on their own farm."""
    severity = analysis.get("severity", "Normal")
    if RISK_ORDER.get(severity, 0) < RISK_ORDER["Watch"]:
        return None
    if farm["user_id"] <= 0:
        return None

    crop_label = CROPS.get(farm["crop"], {}).get("name", {}).get("en", farm["crop"])
    stressed_zones = [z for z in (zone_summary.get("zones") or []) if z["warning_level"] != "Healthy"]
    zone_names = ", ".join(z["zone_name"] for z in stressed_zones) or "Field section"
    aff_acres = zone_summary.get("affected_acres", 0.0)
    aff_pct = zone_summary.get("affected_pct", 0.0)
    hypothesis = stressed_zones[0]["hypothesis"] if stressed_zones else "Possible abiotic or biotic crop stress."
    loc_str = ", ".join(p for p in (farm.get("village"), farm.get("taluka"), farm.get("district")) if p) or farm["district"]
    farmer_lbl = farm.get("farmer_name") or "Farmer"
    acq = analysis.get("acquisition_date") or "Latest"
    rec_action = RISK_ADVICE.get(severity, "Inspect your crop and upload a leaf photo for AI-assisted assessment.")

    title = f"Field Stress Alert: {farm['name']}"
    message = (
        f"Farmer: {farmer_lbl}\n"
        f"Crop: {crop_label} ({zone_summary.get('growth_stage', '')})\n"
        f"Location: {loc_str}\n"
        f"Affected Area: {zone_names} (~{aff_acres} acres / {aff_pct}%)\n"
        f"Severity: {severity} ({zone_summary.get('overall_health', '')})\n"
        f"Observation Date: {acq}\n"
        f"Possible Cause: {hypothesis}\n\n"
        f"Recommended action:\n{rec_action}"
    )

    return db.create_notification({
        "user_id": farm["user_id"],
        "target_farm_id": farm["id"],
        "source_anomaly_id": analysis["anomaly_id"],
        "title": title,
        "message": message,
        "risk_level": severity,
        "affected_crop": crop_label,
        "approx_distance_m": 0,
        "observation_summary": f"{zone_names}: {aff_pct}% affected (NDVI -{analysis.get('ndvi_drop', 0):.2f})",
        "recommended_action": rec_action,
        "field_name": farm.get("name"),
        "farmer_name": farm.get("farmer_name"),
        "village": farm.get("village"),
        "taluka": farm.get("taluka"),
        "district": farm.get("district"),
        "crop_key": farm.get("crop"),
        "ndvi_drop": analysis.get("ndvi_drop"),
        "acquired_date": acq,
        "affected_area_acres": aff_acres,
        "affected_pct": aff_pct,
        "possible_cause": hypothesis,
        "data_source": analysis.get("data_source", "simulated_demo"),
    })
