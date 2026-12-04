# AgroGenius AI - working prototype (CodeRush Hackathon, team Nexaura)

One platform that fuses **disease detection + weather/crop-loss risk + yield forecast + market-price forecast**
into a single farmer decision: **"how much will I earn, what could go wrong, should I treat, when should I sell,
and what should I grow?"**

## What makes it different (your winning pitch)
1. **Profit Pilot** - not four separate predictions. A Monte-Carlo simulation (3,000 scenarios) combines yield
   uncertainty x loss-risk x disease x price forecast -> expected profit, worst case (P10), best case (P90), chance of loss.
2. **Treat-or-not decision** - simulates profit *with* and *without* treatment and tells the farmer which is better.
3. **Sell-or-hold timing** - finds the best selling week after subtracting storage loss and crop shelf-life.
4. **Best crop to grow** - ranks every crop by risk-adjusted profit for the farmer's location and soil.
5. **Explainable risk** - shows *why* risk is high (heat, dry spell, rain, humidity, disease), not just a number.
6. **Uncertainty everywhere** - quantile models give yield ranges; price forecast has confidence bands.
7. **Farmer-first** - English / Kannada / Hindi UI, voice read-out of the advice, works on a phone browser,
   leaf-photo analysis works for any crop even without a trained model.

## Run it (5 minutes)
```bash
python -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
# open http://127.0.0.1:8000
```
First start trains the models (~10 s) and caches them in `models/bundle.joblib`.
Quick engine test (no server needed): `python tests/test_engine.py`

## Project layout
```
app/config.py    crops, cities (indicative numbers - EDIT THESE)
app/models.py    yield (P10/P50/P90), risk classifier + explanations, price forecaster
app/weather.py   Open-Meteo 14-day forecast (live) with offline fallback
app/disease.py   CNN inference (optional) + colour-based lesion/severity analysis
app/profit.py    Monte-Carlo Profit Pilot, sell timing, crop ranking
app/advice.py    EN/KN/HI advice text
app/main.py      FastAPI endpoints: /api/analyze  /api/recommend  /api/prices/{crop}  /api/meta
static/index.html  the farmer dashboard (single file)
train_disease_cnn.py  train the real MobileNetV2 disease model on PlantVillage
```

## Be honest with the judges (important!)
- **Training data for yield / risk / price is synthetic** (rule-based generator) so the prototype runs anywhere.
  The pipeline is real; to make it real-world, drop real data in: `data/prices/<crop>.csv` (columns `date,modal_price`,
  from Agmarknet / data.gov.in) is picked up automatically. Replace `make_yield_data` / `make_risk_data` with KVK/ICAR data.
  The UI shows "Price data: synthetic / agmarknet_csv" so nothing is hidden.
- **Disease CNN**: PlantVillage covers tomato & maize (not paddy/ragi/onion). Without a trained model the app uses
  a colour-based lesion analysis ("demo" label in the UI) - good for severity, NOT a diagnosis.
  Run `train_disease_cnn.py` before the final demo if you can; the app switches to the CNN automatically for tomato/maize.
- Weather is live from Open-Meteo when online, simulated when offline (shown in the UI).
- Kannada/Hindi text: have a native speaker proofread it. Treatment advice is generic - always "confirm with local KVK / agriculture officer".
- Authoring note: engine, API handlers and UI were tested in a sandbox without FastAPI installed (API handlers tested
  with stubs, UI in headless Chromium). Run `uvicorn` once on your machine and click through before the demo.

---
# NEW: AI Soil Lab Report Analyzer & Crop Recommendation

Open the app and click **"AI Soil Lab Report Analyzer"** in the top menu (your Farm Advisor is unchanged).

**Workflow:** 1 Upload lab report (PDF / JPG / PNG, scans OK) → 2 automatic extraction (PDF text + OCR) → 3 farmer verifies / corrects every value
(shown next to the original report) → 4 soil health analysis → 5 state, district, taluk, village, area, irrigation, season, soil type
→ 6 Random-Forest crop model + agronomic suitability score → 7 top-5 crops → 8 yield, cost, revenue, profit → 9 downloadable PDF report.

## Setup (adds 3 packages + the Tesseract OCR program)
```cmd
python -m pip install -r requirements.txt
```
**Tesseract (only needed for scanned PDFs and photos; text PDFs work without it):**
1. Download the Windows installer from https://github.com/UB-Mannheim/tesseract/wiki and install it (keep the default folder).
2. That's it - the app finds `C:\Program Files\Tesseract-OCR\tesseract.exe` automatically. Otherwise set `TESSERACT_CMD` to the full path.
Without Tesseract the page tells the farmer clearly and offers manual entry. First start trains two models (~25 s) and caches them.

Try it with the ready-made test documents in `samples/` (generated test files, not real lab reports):
`1_normal_text_report.pdf`, `2_scanned_report.pdf`, `3_photo_report.jpg`, `4_missing_parameters.pdf`, `5_different_units.pdf`, `6_invalid_document.pdf`, `7_unsupported_layout.pdf`.

## What it does with the report
* Reads pH, N, P, K, organic carbon, EC, sulphur, zinc, iron, copper, manganese, boron; recognises many layouts (tables, "N: 245" lines, label/value on separate lines).
* Detects units (kg/ha, ppm, mg/kg, %, g/kg, dS/m, mS/cm, uS/cm, ...) and **P2O5 / K2O / organic-matter** forms, converts to standard units and shows every conversion.
* **Never invents values.** Missing = blank. Implausible values (e.g. pH 76) are rejected until corrected. OCR "lost decimal point" cases are suggested and flagged.
* Does not extract names, phone numbers or other personal data.

## Honest limits (tell the judges)
* **Crop ML model:** Random Forest, validated with a held-out test set (top-1 / top-5 accuracy vs chance are shown on the dashboard). It is trained on **synthetic samples drawn from agronomic priors**,
  so the validation shows it learned those rules, **not real farm outcomes**. To use real data, add `data/crop_training.csv` (columns in `app/soil/ml.py`; N, P, K must be kg/ha - the popular Kaggle crop dataset uses different NPK units, so it cannot be dropped in as-is).
* **Two separate numbers:** *Suitability score* = transparent rule-based agronomic fit (40% soil, 35% climate, 25% season); *ML likelihood* = the model's vote share among 13 crops. Neither is a "confidence". Ranking blends them 50/50 and says so.
* **Reference ranges** (Soil Health Card-style classes, DTPA critical limits) are indicative and depend on the lab method; the page shows the reference used. Edit `app/soil/reference.py` for your state/lab.
* **Climate** is approximate district-zone data for Karnataka (editable). Other states: farmer enters rainfall, temperature, humidity. Taluk/village are saved but not used for climate.
* **Costs/prices** are indicative placeholders (`app/config.py`); harvest more than 30 weeks away uses the reference price, not a forecast. Profit ranges exclude pest/disease/extreme-weather losses.
* **No fertiliser quantities** are prescribed; advice is general and says to use Soil Health Card / KVK recommendations.
* Reports in English are supported. Reports written mainly in Kannada/Hindi will usually need manual entry.
* The Mongo backend (`MONGODB_URI`) is included but was not tested in the authoring sandbox; the default local-disk backend was.

## Security of uploaded reports
Magic-byte file checks (not just extension), 10 MB / 15-page limits, image-bomb guard, files stored under random IDs outside the web folder, a per-report secret token
(only its hash is stored, sent in a header, never in a URL), `no-store` headers, delete button, auto-purge after 30 days (`SOIL_RETENTION_DAYS`). For a public deployment also add HTTPS, user login and rate limiting.

## Tests
`python tests/test_soil.py` (14 tests: normal PDF, scanned PDF, JPG, missing parameters, different units, invalid document, unsupported layout, validation, security, ML, agronomic sanity)
and `python tests/test_engine.py` (original features).

---
## NEW: Redesigned dashboard (11 sections)

A sidebar now organises everything. Your original Farm Advisor features live on inside these pages. Set **My farm** once (district, crop, area, irrigation) using the chip at the top; every page uses it.

| # | Section | What it does |
|---|---------|--------------|
| 1 | Dashboard | Farm overview: expected profit, loss risk, yield, selling advice, 7-day weather + alerts, market movers, best crops, recent reports |
| 2 | Disease Detection | Leaf photo → disease/severity, what to do, whether treatment pays off, PDF report |
| 3 | Satellite Early Warning | Register your field, then Sentinel-2 NDVI (cloud-masked) is compared with the field's own history and the crop's growth-stage baseline. Shows a risk level (Normal / Watch / Elevated / High) with reasons, a neighbourhood stress map, time-lapse of past scans, alert history and optional Telegram/email alerts |
| 4 | Crop Recommendation | Quick risk-adjusted ranking of 13 crops for your district; link to the lab-report version |
| 5 | Weather Forecast | 14-day forecast for all 31 Karnataka districts, farm alerts (heat, heavy rain, wind, dry spell, fungal-disease weather), best spraying day |
| 6 | Soil Lab Analyzer | Upload soil lab report → verified values → soil health → top-5 crops → PDF (added as #6, which was missing from your list) |
| 7 | Market Intelligence | Price trends, 4/12-week forecast with range, best selling week, 52-week stats, **import real Agmarknet CSV** |
| 8 | Profit Calculator | Investment, loan interest, net profit, ROI, break-even price/yield, price×yield sensitivity table |
| 9 | AI Farming Assistant | Chat + voice in English / Kannada / Hindi using live weather, price and profit data |
| 10 | Farmer Marketplace | Post sell/buy listings, browse, privacy-safe inquiries (phone numbers never public) |
| 11 | Reports & History | Everything you ran, PDF downloads, export/delete |
## Honest limits of the new sections
* **Language:** menu, page titles, assistant, disease/summary text and the weather/price answers work in English/Kannada/Hindi; most other page text is English. Have Kannada/Hindi proofread.
* **Assistant:** answers come from rules over the app's own live data (works offline, no API key). If you set `ANTHROPIC_API_KEY` (optionally `ASSISTANT_MODEL`), questions it cannot match are sent to a Claude model - that optional path was not tested in the authoring sandbox. Scheme facts (PM-KISAN, PMFBY, KCC...) are summaries - confirm on official portals.
* **Weather:** live from Open-Meteo when online; otherwise a clearly-labelled simulated forecast. Alert thresholds are generic guidance, not official IMD warnings.
* **Market:** prices are a synthetic reference series until you import a real CSV (the table shows each crop's source). Set `ALLOW_PRICE_IMPORT=0` to disable import on a shared server.
* **Profit calculator:** the cost split between seed/fertiliser/labour... is a generic assumption - enter your own costs.
* **Marketplace:** JSON-file storage, no login, no payments. Demo listings are labelled. For a public launch add user accounts, phone/OTP verification, moderation, rate limiting and a real database.
* **History:** stored in this browser (localStorage). Clearing browser data loses the keys to soil reports and marketplace listings.

## Tests
`python tests/test_engine.py` (9, original), `python tests/test_soil.py` (14), `python tests/test_dash.py` (8). A browser walkthrough of all 10 sections (22 checks, 0 JavaScript errors) was run in the authoring sandbox with FastAPI replaced by a lightweight stand-in, so run the real server once before the demo.
---
# NEW: Satellite Early Warning (Sentinel-2 crop stress monitoring)

Open the app and click **"Satellite Early Warning"** in the sidebar. It watches the farmer's registered fields from space and flags **possible crop stress** before it is visible from the ground.

**Workflow:** 1 Register a field (draw or place the plot on the map, pick crop, sowing date) → 2 the app fetches recent Sentinel-2 scenes → 3 cloud, shadow and water pixels are masked → 4 NDVI is computed for the field → 5 it is compared with the field's own history and with a crop growth-stage baseline → 6 a risk level is shown with the reasons → 7 nearby fields are compared on the neighbourhood stress map → 8 alerts are stored (and optionally sent).

## What it does
* **Data source:** Sentinel-2 L2A imagery from the Microsoft Planetary Computer STAC API (free, no API key needed for reading public data).
* **Vegetation index:** NDVI = (B08 - B04) / (B08 + B04), using the `SCL` scene-classification band to mask clouds, cloud shadows and water.
* **Anomaly detection:** the latest NDVI is compared with earlier scenes for the same field and with the expected range for the crop's growth stage. A sudden drop or a value well below the baseline raises the risk.
* **Explainable risk levels:** `Normal`, `Watch`, `Elevated`, `High`. Rule-based and transparent, so every alert shows *why* it was raised (NDVI change, acquisition date, cloud cover). The status colours are fixed and always shown with the text label.
* **My Registered Fields:** list, select, re-scan and delete fields (single or "Select multiple").
* **Field & Neighbourhood Stress Map:** Leaflet map with Esri World Imagery and OpenStreetMap layers, a radius selector (for example 3 km), "Fit to my field" and "Re-scan Satellite". Nearby fields are compared **without revealing neighbour names or exact details**.
* **Locations:** village / taluk / district lookup from the LGD Karnataka directory (`data/locations/*.json`, built by `scripts/build_locations.py`), plus OpenStreetMap Nominatim for geocoding.
* **Alert history:** every alert is stored and can be reviewed.
* **Time-lapse and growth timeline:** step through past scans of a field and see the current crop stage (stage guide in `data/crop_stages.json`, marked "verify with KVK").

## Notifications (optional, opt-in)
Alerts can be sent outside the app, only if the farmer opts in. Copy `.env.example` to `.env` and fill in only the channels you need.
* **In-app:** always available.
* **Telegram:** create a bot with BotFather, put the token in `.env`, then link your chat with a one-time code from the Alerts & Preferences page.
* **Email:** SMTP settings in `.env`.
* **Console:** used automatically when no credentials are set (good for testing).
* **SMS / WhatsApp:** placeholders only. India needs DLT registration and approved templates before they can be enabled.
* Messages use the wording **"possible crop stress"**, are available in English and Kannada, and respect quiet hours and a per-field 24-hour rate limit.

## Honest limits (tell the judges)
* **It estimates, it does not diagnose.** NDVI shows how green the field looks from space. A low value can come from drought, pests, disease, nutrient problems, harvest, ploughing or a mis-drawn boundary. The app says "possible crop stress" and asks the farmer to **verify in the field and confirm with the local KVK / agriculture officer**.
* **Clouds:** Sentinel-2 cannot see through cloud. In the monsoon there may be no usable scene for weeks, and the page shows the date of the last clear scene instead of guessing.
* **Resolution:** 10 m pixels. Very small or narrow plots (a fraction of an acre) are noisy.
* **Revisit time:** about every 5 days at best.
* **Baselines and thresholds** are indicative agronomic rules, not trained on local yield outcomes. Edit them in `app/satellite/` for your crop and region.
* **Internet needed:** satellite lookups need access to Planetary Computer. Offline, the page says so rather than showing fake data.
* **Demo data** is labelled `[DEMO]` wherever it is simulated.

## Tests
`python -u tests/test_satellite.py` (fields, scans, risk rules, delete, notifications with mocked Telegram/SMTP) and `python -u tests/test_stages_and_timelapse.py` (growth stage and time-lapse frames).

---
# NEW: Updates to the existing sections

These notes **supersede** the older notes above where they differ.

* **Accounts and security:** sign-up / login is now included (PBKDF2-SHA256 password hashing, HMAC-signed HttpOnly session cookies, login rate limiting). Fields, preferences and alerts belong to the logged-in user. The older "no login" notes for the Marketplace and Soil sections describe the original prototype.
* **App address:** open `http://127.0.0.1:8000/app` after starting the server with `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
* **Disease Detection:**
  * Gives the most likely disease **for the selected crop**, a plain-language explanation, non-chemical steps first, and medicine options by **active ingredient only** (no doses; "dose and waiting period as per product label, confirm with KVK").
  * Uses the trained CNN only for crops listed in `models/model_card.json`. Otherwise it uses a guided symptom check plus the colour estimate, and labels the result clearly as an estimate.
  * `data/disease_knowledge.json` is drafted content and **must be reviewed by a KVK / agriculture officer** before real farmers use it.
  * Train your own model: place images in `data/plantvillage/` and `data/cotton/` (folder layout `<crop>___<disease>` or `data/cotton/<Disease>/`), then run `python prepare_disease_data.py` and `python train_disease_cnn.py --quick --crops cotton` (quick pipeline test), then `python train_disease_cnn.py --crops cotton,tomato,maize --epochs 20`. Datasets are **not** included in the repository.
* **Talk to a KVK:** the nearest Krishi Vigyan Kendra is shown with call, directions and a "share diagnosis" button. Data comes from `data/kvk_directory.json` (import real data with `python import_kvk_directory.py`). Check every phone number and its `last_verified` date before release. The national Kisan Call Centre number is kept in a config constant; verify it on the official source.
* **Installable app (PWA):** the site can be added to a phone home screen (needs https on a phone). The service worker caches only static files, never `/api/` data.
* **Theme and animation:** new green, nature-style theme with animations that respect `prefers-reduced-motion`.
* **Admin endpoints:** model loading and training endpoints are protected by `ADMIN_TOKEN` in `.env`. The DL Model Config page has been removed from the farmer-facing UI.

## Setup additions
```bash
pip install -r requirements.txt          # core app
pip install -r requirements-ml.txt       # optional: TensorFlow for the disease CNN
cp .env.example .env                     # Windows: copy .env.example .env
```
`.env`, `data/*.db`, trained models and datasets are **not** in the repository (see `.gitignore`). The soil crop model and the other cached models are rebuilt on first start.

## Deployment notes
`Procfile`, `runtime.txt` and a `/health` endpoint are included. On a free host, SQLite files may be wiped on restart unless you attach a persistent disk, and TensorFlow may not fit in memory (the app falls back to the colour estimate without it). Put all secrets in the host's environment variables, never in the repository.
