"""Seasonal climate defaults per district (approximate zone values; farmer can override)."""
from .reference import DISTRICTS, SEASONS, ZONES


def climate_for(state, district, season):
    """Returns dict(temp, rain, rh, source) or None when we have no data (farmer must enter values)."""
    if season not in SEASONS:
        return None
    if (state or "").strip().lower() != "karnataka" or district not in DISTRICTS:
        return None
    zone = DISTRICTS[district][0]
    c = dict(ZONES[zone][season])
    c["source"] = f"Approximate {zone.replace('_', ' ')} zone climate for {SEASONS[season]['label'].split(' (')[0]} - edit if you know your local values"
    c["zone"] = zone
    return c
