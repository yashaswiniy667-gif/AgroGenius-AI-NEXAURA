"""Static configuration: crops, cities, paths.

IMPORTANT: every number below is an *indicative placeholder* (rough Karnataka
figures) so the prototype runs end-to-end. Replace with real data
(KVK / Agmarknet / state agriculture dept.) before any real-world use.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
STATIC_DIR = ROOT / "static"

LANGS = ["en", "kn", "hi"]

# yield in quintals/acre, price in Rs/quintal, cost in Rs/acre
CROPS = {
    "paddy": dict(name={"en": "Paddy (Rice)", "kn": "ಭತ್ತ", "hi": "धान"},
        base_yield=22, base_price=2250, cost=28000, duration_weeks=18,
        t_opt=(24, 32), rain_opt=(700, 1200), ph_opt=(5.5, 7.0), water_need=0.9,
        heat_sens=0.5, drought_sens=0.9, rain_sens=0.4,
        price_vol=0.05, price_amp=0.06, price_peak_doy=60, storage_loss=0.003, max_hold=12, treat_cost=2500),
    "ragi": dict(name={"en": "Ragi (Finger Millet)", "kn": "ರಾಗಿ", "hi": "रागी"},
        base_yield=8, base_price=4200, cost=14000, duration_weeks=16,
        t_opt=(20, 30), rain_opt=(350, 600), ph_opt=(5.0, 7.5), water_need=0.3,
        heat_sens=0.3, drought_sens=0.4, rain_sens=0.3,
        price_vol=0.06, price_amp=0.07, price_peak_doy=120, storage_loss=0.002, max_hold=12, treat_cost=1500),
    "maize": dict(name={"en": "Maize", "kn": "ಮೆಕ್ಕೆಜೋಳ", "hi": "मक्का"},
        base_yield=28, base_price=2100, cost=22000, duration_weeks=16,
        t_opt=(21, 30), rain_opt=(450, 750), ph_opt=(5.8, 7.2), water_need=0.6,
        heat_sens=0.6, drought_sens=0.7, rain_sens=0.5,
        price_vol=0.09, price_amp=0.10, price_peak_doy=150, storage_loss=0.004, max_hold=8, treat_cost=2200),
    "tomato": dict(name={"en": "Tomato", "kn": "ಟೊಮೇಟೊ", "hi": "टमाटर"},
        base_yield=120, base_price=1500, cost=70000, duration_weeks=14,
        t_opt=(20, 28), rain_opt=(400, 700), ph_opt=(6.0, 7.0), water_need=0.7,
        heat_sens=0.9, drought_sens=0.7, rain_sens=0.9,
        price_vol=0.24, price_amp=0.35, price_peak_doy=170, storage_loss=0.025, max_hold=1, treat_cost=4500),
    "onion": dict(name={"en": "Onion", "kn": "ಈರುಳ್ಳಿ", "hi": "प्याज"},
        base_yield=80, base_price=1800, cost=55000, duration_weeks=18,
        t_opt=(15, 28), rain_opt=(350, 600), ph_opt=(6.0, 7.5), water_need=0.5,
        heat_sens=0.6, drought_sens=0.6, rain_sens=0.8,
        price_vol=0.18, price_amp=0.28, price_peak_doy=300, storage_loss=0.008, max_hold=10, treat_cost=3500),
    "groundnut": dict(name={"en": "Groundnut", "kn": "ಕಡಲೆಕಾಯಿ", "hi": "मूंगफली"},
        base_yield=8, base_price=6300, cost=20000, duration_weeks=15,
        t_opt=(22, 32), rain_opt=(400, 650), ph_opt=(6.0, 7.0), water_need=0.4,
        heat_sens=0.4, drought_sens=0.6, rain_sens=0.5,
        price_vol=0.07, price_amp=0.08, price_peak_doy=90, storage_loss=0.003, max_hold=10, treat_cost=2000),
}

# Maps our crops to PlantVillage class-name prefixes (CNN only covers these).
CROP_TO_PV = {"tomato": "Tomato", "maize": "Corn_(maize)"}

# Kharif-season climate normals (indicative): lat, lon, mean temp C, seasonal rain mm, mean RH %
CITIES = {
    "Davangere": dict(lat=14.4644, lon=75.9218, temp=27.0, rain=500, rh=68),
    "Bengaluru": dict(lat=12.9716, lon=77.5946, temp=24.5, rain=650, rh=72),
    "Mysuru":    dict(lat=12.2958, lon=76.6394, temp=25.5, rain=520, rh=70),
    "Hubballi":  dict(lat=15.3647, lon=75.1240, temp=26.0, rain=450, rh=70),
    "Belagavi":  dict(lat=15.8497, lon=74.4977, temp=24.5, rain=700, rh=78),
    "Mandya":    dict(lat=12.5218, lon=76.8951, temp=26.5, rain=450, rh=68),
    "Tumakuru":  dict(lat=13.3379, lon=77.1173, temp=25.5, rain=480, rh=68),
}


# ---- Extra crops (added for the Soil Lab Report Analyzer). Indicative placeholders, like the rest. ----
CROPS.update({
    "jowar": dict(name={"en": "Jowar (Sorghum)", "kn": "ಜೋಳ", "hi": "ज्वार"},
        base_yield=10, base_price=3200, cost=14000, duration_weeks=16,
        t_opt=(25, 32), rain_opt=(350, 600), ph_opt=(6.0, 8.0), water_need=0.3,
        heat_sens=0.3, drought_sens=0.4, rain_sens=0.3,
        price_vol=0.07, price_amp=0.08, price_peak_doy=150, storage_loss=0.002, max_hold=12, treat_cost=1500),
    "tur": dict(name={"en": "Tur (Pigeonpea)", "kn": "ತೊಗರಿ", "hi": "अरहर (तुअर)"},
        base_yield=5, base_price=7500, cost=17000, duration_weeks=24,
        t_opt=(20, 30), rain_opt=(600, 1000), ph_opt=(6.0, 7.5), water_need=0.4,
        heat_sens=0.4, drought_sens=0.5, rain_sens=0.6,
        price_vol=0.10, price_amp=0.10, price_peak_doy=60, storage_loss=0.002, max_hold=12, treat_cost=2500),
    "sunflower": dict(name={"en": "Sunflower", "kn": "ಸೂರ್ಯಕಾಂತಿ", "hi": "सूरजमुखी"},
        base_yield=5, base_price=6500, cost=17000, duration_weeks=14,
        t_opt=(20, 30), rain_opt=(400, 650), ph_opt=(6.5, 8.0), water_need=0.4,
        heat_sens=0.4, drought_sens=0.5, rain_sens=0.4,
        price_vol=0.08, price_amp=0.08, price_peak_doy=100, storage_loss=0.004, max_hold=10, treat_cost=2000),
    "soybean": dict(name={"en": "Soybean", "kn": "ಸೋಯಾಬೀನ್", "hi": "सोयाबीन"},
        base_yield=8, base_price=4500, cost=17000, duration_weeks=14,
        t_opt=(22, 30), rain_opt=(500, 800), ph_opt=(6.0, 7.5), water_need=0.5,
        heat_sens=0.4, drought_sens=0.6, rain_sens=0.6,
        price_vol=0.12, price_amp=0.12, price_peak_doy=120, storage_loss=0.003, max_hold=10, treat_cost=2200),
    "cotton": dict(name={"en": "Cotton", "kn": "ಹತ್ತಿ", "hi": "कपास"},
        base_yield=8, base_price=7000, cost=35000, duration_weeks=26,
        t_opt=(21, 32), rain_opt=(600, 1000), ph_opt=(6.0, 8.0), water_need=0.6,
        heat_sens=0.4, drought_sens=0.5, rain_sens=0.6,
        price_vol=0.09, price_amp=0.09, price_peak_doy=60, storage_loss=0.002, max_hold=12, treat_cost=5000),
    "bengalgram": dict(name={"en": "Bengal gram (Chickpea)", "kn": "ಕಡಲೆ", "hi": "चना"},
        base_yield=5, base_price=5500, cost=14000, duration_weeks=16,
        t_opt=(15, 28), rain_opt=(60, 250), ph_opt=(6.0, 8.0), water_need=0.2,
        heat_sens=0.6, drought_sens=0.3, rain_sens=0.6,
        price_vol=0.08, price_amp=0.09, price_peak_doy=120, storage_loss=0.002, max_hold=12, treat_cost=2200),
    "greengram": dict(name={"en": "Green gram (Moong)", "kn": "ಹೆಸರುಕಾಳು", "hi": "मूंग"},
        base_yield=3.5, base_price=8000, cost=10000, duration_weeks=10,
        t_opt=(25, 35), rain_opt=(350, 600), ph_opt=(6.2, 7.5), water_need=0.3,
        heat_sens=0.3, drought_sens=0.5, rain_sens=0.6,
        price_vol=0.10, price_amp=0.10, price_peak_doy=90, storage_loss=0.002, max_hold=12, treat_cost=1500),
})


# ---- all Karnataka districts usable everywhere (weather, advisor, market, ...). Climate = kharif zone normals ----
def _extend_cities():
    from .soil.reference import DISTRICTS, ZONES
    for name, (zone, lat, lon) in DISTRICTS.items():
        z = ZONES[zone]["kharif"]
        CITIES.setdefault(name, dict(lat=lat, lon=lon, temp=z["temp"], rain=z["rain"], rh=z["rh"]))


_extend_cities()
