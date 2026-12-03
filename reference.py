"""Reference data for the Soil Lab Report Analyzer.

ALL numbers here are INDICATIVE and editable. Ratings follow the commonly used Indian
"Soil Health Card"-style classes (kg/ha, elemental P and K). Different labs / states use
different extraction methods (Olsen vs Bray for P, DTPA for micronutrients, ...), so the
analyser always shows the reference it used plus a method caution.
"""

SEASONS = {
    "kharif": dict(label="Kharif (Jun-Oct, monsoon)", start=(6, 15)),
    "rabi":   dict(label="Rabi (Oct-Feb, winter)", start=(10, 15)),
    "summer": dict(label="Summer (Feb-May, irrigated)", start=(2, 15)),
}

IRRIGATION = {
    "assured": "Assured (canal / borewell / drip, available through the crop)",
    "limited": "Limited (a few protective irrigations)",
    "none": "None (fully rain-fed)",
}
IRR_COMPENSATION = {"assured": 0.85, "limited": 0.5, "none": 0.0}

SOIL_TYPES = {
    "red": "Red soil", "black": "Black (regur) soil", "alluvial": "Alluvial soil",
    "laterite": "Laterite soil", "sandy": "Sandy soil", "loamy": "Loamy / mixed soil",
}

# ---- Indicative seasonal climate by agro-climatic zone (rounded, NOT official IMD normals) ----
ZONES = {
    "coastal":        {"kharif": dict(temp=26.5, rain=2800, rh=88), "rabi": dict(temp=26.5, rain=130, rh=70), "summer": dict(temp=29.0, rain=330, rh=75)},
    "malnad":         {"kharif": dict(temp=23.5, rain=1500, rh=85), "rabi": dict(temp=21.5, rain=110, rh=65), "summer": dict(temp=26.5, rain=250, rh=60)},
    "south_interior": {"kharif": dict(temp=26.0, rain=480,  rh=70), "rabi": dict(temp=23.5, rain=130, rh=60), "summer": dict(temp=29.0, rain=160, rh=50)},
    "north_interior": {"kharif": dict(temp=26.5, rain=520,  rh=68), "rabi": dict(temp=23.0, rain=90,  rh=52), "summer": dict(temp=31.0, rain=110, rh=40)},
    "bengaluru":      {"kharif": dict(temp=24.5, rain=620,  rh=72), "rabi": dict(temp=21.5, rain=170, rh=62), "summer": dict(temp=27.0, rain=190, rh=50)},
}

# Karnataka districts (HQ coordinates rounded) -> zone
DISTRICTS = {
    "Bagalkot": ("north_interior", 16.18, 75.70), "Ballari": ("north_interior", 15.14, 76.92),
    "Belagavi": ("north_interior", 15.85, 74.50), "Bengaluru Rural": ("bengaluru", 13.30, 77.54),
    "Bengaluru Urban": ("bengaluru", 12.97, 77.59), "Bidar": ("north_interior", 17.91, 77.52),
    "Chamarajanagar": ("south_interior", 11.93, 76.94), "Chikkaballapura": ("south_interior", 13.43, 77.73),
    "Chikkamagaluru": ("malnad", 13.32, 75.77), "Chitradurga": ("south_interior", 14.23, 76.40),
    "Dakshina Kannada": ("coastal", 12.91, 74.86), "Davanagere": ("south_interior", 14.47, 75.92),
    "Dharwad": ("north_interior", 15.46, 75.01), "Gadag": ("north_interior", 15.43, 75.63),
    "Hassan": ("malnad", 13.00, 76.10), "Haveri": ("north_interior", 14.79, 75.40),
    "Kalaburagi": ("north_interior", 17.33, 76.83), "Kodagu": ("malnad", 12.42, 75.74),
    "Kolar": ("south_interior", 13.14, 78.13), "Koppal": ("north_interior", 15.35, 76.15),
    "Mandya": ("south_interior", 12.52, 76.90), "Mysuru": ("south_interior", 12.30, 76.64),
    "Raichur": ("north_interior", 16.21, 77.36), "Ramanagara": ("south_interior", 12.72, 77.28),
    "Shivamogga": ("malnad", 13.93, 75.57), "Tumakuru": ("south_interior", 13.34, 77.10),
    "Udupi": ("coastal", 13.34, 74.75), "Uttara Kannada": ("coastal", 14.81, 74.13),
    "Vijayanagara": ("north_interior", 15.27, 76.39), "Vijayapura": ("north_interior", 16.83, 75.71),
    "Yadgir": ("north_interior", 16.77, 77.14),
}

# ---- Parameters: label, canonical unit, plausible range (canonical), selectable input units ----
PARAMS = {
    "ph": dict(label="Soil pH", unit="", lo=3.0, hi=10.5, units=[""], group="main"),
    "n":  dict(label="Available Nitrogen (N)", unit="kg/ha", lo=20, hi=1500, units=["kg/ha", "ppm", "kg/acre", "lb/ac"], group="main"),
    "p":  dict(label="Available Phosphorus (P)", unit="kg/ha", lo=0.5, hi=300, units=["kg/ha", "ppm", "kg/acre", "lb/ac"], group="main"),
    "k":  dict(label="Available Potassium (K)", unit="kg/ha", lo=10, hi=1500, units=["kg/ha", "ppm", "kg/acre", "lb/ac"], group="main"),
    "oc": dict(label="Organic Carbon (OC)", unit="%", lo=0.05, hi=5.0, units=["%", "g/kg"], group="main"),
    "ec": dict(label="Electrical Conductivity (EC)", unit="dS/m", lo=0.01, hi=20, units=["dS/m", "mS/cm", "uS/cm", "mS/m"], group="main"),
    "s":  dict(label="Sulphur (S)", unit="ppm", lo=1, hi=200, units=["ppm", "kg/ha"], group="micro"),
    "zn": dict(label="Zinc (Zn)", unit="ppm", lo=0.05, hi=20, units=["ppm", "kg/ha"], group="micro"),
    "fe": dict(label="Iron (Fe)", unit="ppm", lo=0.5, hi=200, units=["ppm", "kg/ha"], group="micro"),
    "cu": dict(label="Copper (Cu)", unit="ppm", lo=0.02, hi=20, units=["ppm", "kg/ha"], group="micro"),
    "mn": dict(label="Manganese (Mn)", unit="ppm", lo=0.1, hi=100, units=["ppm", "kg/ha"], group="micro"),
    "b":  dict(label="Boron (B)", unit="ppm", lo=0.05, hi=10, units=["ppm", "kg/ha"], group="micro"),
}
# informational values we can read but do not use for ratings
EXTRA_LABELS = {"n_total": "Total Nitrogen (not comparable with available N)", "om": "Organic Matter"}

# ---- Ratings (kg/ha elemental for N, P, K; % for OC; dS/m for EC; ppm for micronutrients) ----
REF = {
    "n":  dict(low=280, high=560,  text="Low <280, Medium 280-560, High >560 kg/ha (alkaline permanganate)"),
    "p":  dict(low=10,  high=25,   text="Low <10, Medium 10-25, High >25 kg/ha as P (Olsen). Bray/Mehlich labs use different limits"),
    "k":  dict(low=108, high=280,  text="Low <108, Medium 108-280, High >280 kg/ha as K (ammonium acetate)"),
    "oc": dict(low=0.5, high=0.75, text="Low <0.50%, Medium 0.50-0.75%, High >0.75% (Walkley-Black)"),
}
MICRO_CRITICAL = {
    "s":  (10.0, "Sulphur below ~10 ppm (0.15% CaCl2) is considered deficient"),
    "zn": (0.6,  "Zinc below ~0.6 ppm (DTPA) is considered deficient"),
    "fe": (4.5,  "Iron below ~4.5 ppm (DTPA) is considered deficient"),
    "cu": (0.2,  "Copper below ~0.2 ppm (DTPA) is considered deficient"),
    "mn": (1.0,  "Manganese below ~1.0 ppm (DTPA) is considered deficient"),
    "b":  (0.5,  "Boron below ~0.5 ppm (hot-water) is considered deficient"),
}
EC_CLASSES = [(1.0, "Normal"), (2.0, "Slightly saline"), (3.0, "Moderately saline"), (1e9, "Highly saline")]
PH_CLASSES = [(5.5, "Strongly acidic"), (6.5, "Moderately acidic"), (7.5, "Neutral"),
              (8.5, "Moderately alkaline"), (1e9, "Strongly alkaline")]

# ---- Per-crop soil/agronomy profile (priors for suitability + ML training data) ----
# seasons: fit 0-100 per season; ec_limit: 1:2 EC (dS/m) above which the crop is at risk
# demand: crop need for available N/P/K; fixes_n: legume; fertility: typical soil fertility where grown
SOIL_PROFILE = {
    "paddy":      dict(seasons=dict(kharif=100, rabi=70, summer=70), soil_types=["alluvial", "black", "red", "laterite", "loamy"],
                       ec_limit=3.0, demand=dict(n="high", p="medium", k="medium"), fixes_n=False, micro=["zn"],
                       fertility="medium", zones=["coastal", "malnad", "south_interior", "north_interior"], irrigation="high", rh=(60, 90),
                       risks=["Blast disease and brown planthopper are common problems", "Needs assured water; water management is critical"]),
    "ragi":       dict(seasons=dict(kharif=100, rabi=60, summer=60), soil_types=["red", "loamy", "laterite", "sandy"],
                       ec_limit=2.0, demand=dict(n="medium", p="low", k="low"), fixes_n=False, micro=["zn"],
                       fertility="low", zones=["south_interior", "bengaluru"], irrigation="low", rh=(50, 85),
                       risks=["Blast disease in humid spells", "Moderate price; income depends strongly on yield"]),
    "maize":      dict(seasons=dict(kharif=100, rabi=85, summer=70), soil_types=["red", "black", "alluvial", "loamy"],
                       ec_limit=2.0, demand=dict(n="high", p="medium", k="medium"), fixes_n=False, micro=["zn"],
                       fertility="medium", zones=["south_interior", "north_interior", "malnad"], irrigation="medium", rh=(50, 80),
                       risks=["Fall armyworm is a major pest", "Waterlogging at seedling and tasselling damages yield"]),
    "jowar":      dict(residual=True, seasons=dict(kharif=100, rabi=100, summer=50), soil_types=["black", "red", "alluvial", "loamy"],
                       ec_limit=3.0, demand=dict(n="medium", p="low", k="low"), fixes_n=False, micro=["zn", "fe"],
                       fertility="low", zones=["north_interior", "south_interior"], irrigation="low", rh=(35, 75),
                       risks=["Shoot fly and grain mold are common problems", "Rabi crop depends on stored soil moisture"]),
    "tur":        dict(seasons=dict(kharif=100, rabi=40, summer=0), soil_types=["red", "black", "loamy"],
                       ec_limit=1.0, demand=dict(n="low", p="medium", k="low"), fixes_n=True, micro=["s", "zn"],
                       fertility="low", zones=["north_interior", "south_interior"], irrigation="low", rh=(45, 80),
                       risks=["Pod borer and wilt are major risks", "Needs well-drained soil; waterlogging is damaging", "Long duration exposes it to late-season dry spells"]),
    "groundnut":  dict(seasons=dict(kharif=100, rabi=80, summer=80), soil_types=["red", "sandy", "loamy", "laterite"],
                       ec_limit=2.0, demand=dict(n="low", p="medium", k="medium"), fixes_n=True, micro=["s", "b", "zn"],
                       fertility="low", zones=["south_interior", "north_interior"], irrigation="medium", rh=(45, 80),
                       risks=["Leaf spot (tikka) and aflatoxin risk at harvest and storage", "Heavy clay soils hamper pod development"]),
    "sunflower":  dict(residual=True, seasons=dict(kharif=100, rabi=100, summer=80), soil_types=["black", "red", "loamy", "alluvial"],
                       ec_limit=3.0, demand=dict(n="medium", p="medium", k="medium"), fixes_n=False, micro=["b", "s"],
                       fertility="medium", zones=["north_interior", "south_interior"], irrigation="low", rh=(35, 75),
                       risks=["Downy mildew and bird damage at maturity", "Boron deficiency can reduce seed set"]),
    "soybean":    dict(seasons=dict(kharif=100, rabi=20, summer=0), soil_types=["black", "red", "loamy"],
                       ec_limit=2.0, demand=dict(n="low", p="medium", k="medium"), fixes_n=True, micro=["s", "zn", "b"],
                       fertility="medium", zones=["north_interior"], irrigation="low", rh=(55, 85),
                       risks=["Yellow mosaic and rust diseases", "Excess rain at harvest reduces seed quality"]),
    "cotton":     dict(seasons=dict(kharif=100, rabi=20, summer=20), soil_types=["black", "red", "alluvial"],
                       ec_limit=3.0, demand=dict(n="high", p="medium", k="high"), fixes_n=False, micro=["zn", "b", "s"],
                       fertility="medium", zones=["north_interior", "south_interior"], irrigation="medium", rh=(40, 75),
                       risks=["Pink bollworm and whitefly are major pests", "High input cost; income depends on picking labour and price"]),
    "bengalgram": dict(residual=True, seasons=dict(kharif=0, rabi=100, summer=0), soil_types=["black", "loamy", "red"],
                       ec_limit=1.0, demand=dict(n="low", p="medium", k="low"), fixes_n=True, micro=["zn", "s"],
                       fertility="low", zones=["north_interior", "south_interior"], irrigation="low", rh=(30, 65),
                       risks=["Fusarium wilt and pod borer", "Needs residual soil moisture; rain or dew at flowering hurts"]),
    "greengram":  dict(seasons=dict(kharif=100, rabi=70, summer=80), soil_types=["loamy", "red", "black"],
                       ec_limit=1.0, demand=dict(n="low", p="medium", k="low"), fixes_n=True, micro=["zn", "s"],
                       fertility="low", zones=["north_interior", "south_interior"], irrigation="low", rh=(50, 85),
                       risks=["Yellow mosaic virus (whitefly-borne)", "Heavy rain at pod maturity causes shattering and sprouting"]),
    "tomato":     dict(seasons=dict(kharif=80, rabi=100, summer=70), soil_types=["red", "loamy", "alluvial"],
                       ec_limit=2.0, demand=dict(n="high", p="high", k="high"), fixes_n=False, micro=["b", "zn"],
                       fertility="high", zones=["south_interior", "bengaluru"], irrigation="high", rh=(50, 80),
                       risks=["Leaf curl virus, blight and wilt are common", "Highly volatile prices; glut-and-crash risk"]),
    "onion":      dict(seasons=dict(kharif=70, rabi=100, summer=50), soil_types=["red", "loamy", "alluvial", "black"],
                       ec_limit=1.0, demand=dict(n="medium", p="medium", k="high"), fixes_n=False, micro=["s", "zn"],
                       fertility="medium", zones=["north_interior", "south_interior"], irrigation="medium", rh=(45, 75),
                       risks=["Purple blotch, thrips and bulb rot in wet weather", "Price crashes at peak arrival are common"]),
}
FERTILITY = {  # typical available-nutrient ranges of soils where such crops are grown
    "low":    dict(n=(150, 330), p=(4, 18),  k=(80, 190),  oc=(0.30, 0.65)),
    "medium": dict(n=(220, 460), p=(9, 30),  k=(130, 300), oc=(0.45, 0.85)),
    "high":   dict(n=(300, 620), p=(16, 55), k=(200, 460), oc=(0.60, 1.20)),
}
RESIDUAL_SEASONS = ("rabi",)   # crops with residual=True can use stored monsoon moisture on black soil in these seasons
EC_YIELD_LOSS_PER_DS = 0.10   # assumption: 10% yield loss per dS/m above the crop's EC limit (floor 50%)
