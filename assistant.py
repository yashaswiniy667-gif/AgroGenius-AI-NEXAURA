"""AI Farming Assistant (English / Kannada / Hindi).

Default mode answers from the app's own live data (weather, price forecasts, recommendations, profit model)
using keyword intent detection - works offline, no API key. If ANTHROPIC_API_KEY is set, questions that match
no intent are forwarded to a Claude model with the farmer's context (that path is optional and was not
exercised in the authoring sandbox). Kannada/Hindi texts should be proofread by a native speaker.
"""
import json
import os
import urllib.request

from . import advice, intel, models, profit, profitcalc
from .config import CITIES, CROPS
from .weather import get_weather

VIEW = {
    "disease": {"en": "Open Disease Detection", "kn": "ರೋಗ ಪತ್ತೆ ತೆರೆಯಿರಿ", "hi": "रोग पहचान खोलें"},
    "soil": {"en": "Open Soil Lab Analyzer", "kn": "ಮಣ್ಣು ವಿಶ್ಲೇಷಣೆ ತೆರೆಯಿರಿ", "hi": "मिट्टी विश्लेषण खोलें"},
    "profit": {"en": "Open Profit Calculator", "kn": "ಲಾಭ ಕ್ಯಾಲ್ಕುಲೇಟರ್ ತೆರೆಯಿರಿ", "hi": "मुनाफ़ा कैलकुलेटर खोलें"},
    "market": {"en": "Open Market Intelligence", "kn": "ಮಾರುಕಟ್ಟೆ ಮಾಹಿತಿ ತೆರೆಯಿರಿ", "hi": "बाज़ार जानकारी खोलें"},
    "weather": {"en": "Open Weather Forecast", "kn": "ಹವಾಮಾನ ತೆರೆಯಿರಿ", "hi": "मौसम खोलें"},
    "crop": {"en": "Open Crop Recommendation", "kn": "ಬೆಳೆ ಶಿಫಾರಸು ತೆರೆಯಿರಿ", "hi": "फसल सिफारिश खोलें"},
    "marketplace": {"en": "Open Farmer Marketplace", "kn": "ರೈತ ಮಾರುಕಟ್ಟೆ ತೆರೆಯಿರಿ", "hi": "किसान बाज़ार खोलें"},
}

KEYWORDS = {
    "greet": ["hello", "hi ", "hey", "namaste", "namaskara", "ನಮಸ್ಕಾರ", "ನಮಸ್ತೆ", "नमस्ते", "नमस्कार"],
    "spray": ["spray", "pesticide", "insecticide", "fungicide", "ಸಿಂಪಡ", "ಔಷಧ", "छिड़काव", "स्प्रे", "दवा"],
    "weather": ["weather", "rain", "forecast", "temperature", "heat", "wind", "ಹವಾಮಾನ", "ಮಳೆ", "ಬಿಸಿಲು", "मौसम", "बारिश", "बरसात", "तापमान", "mausam", "baarish", "male "],
    "sell": ["when to sell", "sell", "hold", "store", "ಮಾರಾಟ", "ಯಾವಾಗ ಮಾರ", "बेच", "कब बेचें"],
    "price": ["price", "rate", "mandi", "market", "bhav", "ಬೆಲೆ", "ದರ", "ಮಾರುಕಟ್ಟೆ", "भाव", "कीमत", "दाम", "मंडी", "बाज़ार", "बाजार"],
    "disease": ["disease", "pest", "leaf", "spots", "blight", "yellow", "wilt", "virus", "fungus", "insect", "ರೋಗ", "ಕೀಟ", "ಎಲೆ", "ಚುಕ್ಕೆ", "रोग", "कीट", "पत्ती", "पत्तों", "धब्बे"],
    "soil": ["soil", "fertilizer", "fertiliser", "nutrient", "manure", "compost", "ph ", "npk", "urea", "ಮಣ್ಣು", "ಗೊಬ್ಬರ", "ಪೋಷಕ", "मिट्टी", "खाद", "उर्वरक", "पोषक"],
    "irrigation": ["irrigat", "water", "drip", "sprinkler", "drought", "ನೀರಾವರಿ", "ನೀರು", "ಹನಿ", "सिंचाई", "पानी", "ड्रिप"],
    "crop": ["which crop", "what to grow", "what should i grow", "best crop", "recommend", "grow", "sow", "plant", "ಯಾವ ಬೆಳೆ", "ಬೆಳೆ ಶಿಫಾರಸು", "ಬಿತ್ತನೆ", "कौन सी फसल", "कौनसी फसल", "क्या उगाएं", "बुवाई", "फसल सुझाव"],
    "profit": ["profit", "income", "earn", "cost", "loss", "invest", "ಲಾಭ", "ಆದಾಯ", "ಖರ್ಚು", "ನಷ್ಟ", "मुनाफ़ा", "मुनाफा", "लाभ", "कमाई", "खर्च", "नुकसान"],
    "scheme": ["scheme", "subsidy", "insurance", "loan", "kcc", "pm-kisan", "pm kisan", "pmfby", "enam", "soil health card", "ಯೋಜನೆ", "ವಿಮೆ", "ಸಾಲ", "ಸಬ್ಸಿಡಿ", "योजना", "बीमा", "ऋण", "सब्सिडी", "कर्ज"],
}
PRIORITY = ["scheme", "spray", "sell", "disease", "soil", "irrigation", "weather", "price", "profit", "crop", "greet"]

T = {
    "en": dict(
        greet="Hello! I'm your AgroGenius farming assistant. Ask me about weather, spraying time, prices, when to sell, which crop to grow, diseases, soil, irrigation, profit, or government schemes.",
        weather="{place}: next 14 days - average high {tmax} °C, about {rain} mm rain ({rainy} rainy days). {alert}",
        no_alert="No major weather alerts right now.", alert="Top alert: {title} - {text}",
        spray="Spraying: {reason}", spray_when="Best spraying day: {date}. ",
        price="{crop}: about Rs {now} per quintal now. Forecast {chg}% over the next 4 weeks ({trend}). Price source: {src}.",
        price_all="Prices expected to rise soon: {up}. Expected to fall: {down}. Tell me a crop name for details.",
        sell="{crop}: {text}",
        crop="Best options for {place} right now (risk-adjusted profit estimate): {list}. For a more accurate answer, upload your soil lab report in the Soil Lab Analyzer.",
        profit="For {area} acres of {crop} in {place}, a typical model estimate is about Rs {net} profit (cost Rs {cost}, revenue Rs {rev}). Use the Profit Calculator with your own costs for a better number.",
        disease="For disease problems, open Disease Detection and upload a clear leaf photo - I will identify the likely problem, rate its severity and say whether treatment pays off. Meanwhile: remove badly affected leaves, avoid wetting the leaves, and confirm with your KVK / agriculture officer before spraying.",
        soil="Test your soil at a government or private laboratory and upload the report in the Soil Lab Analyzer - I will rate it and suggest crops and improvements. Meanwhile: add compost or farmyard manure regularly and avoid heavy fertiliser doses without a soil test.",
        irr_dry="The forecast shows {dry} dry days in the next 14. Plan irrigation for moisture-sensitive stages and use mulch to save water.",
        irr="Irrigate by crop stage and soil moisture: light and frequent on sandy soil, avoid waterlogging on black soil, irrigate early morning or evening, and use mulch or drip to save water.",
        scheme=("Common schemes (details and amounts change - confirm on the official portal or at your Raitha Samparka Kendra / bank):\n"
                "- PM-KISAN: income support for eligible farmer families (Rs 6,000 per year in three instalments).\n"
                "- PMFBY (crop insurance): cover against yield loss from natural calamities, pests and diseases; enrol before the cut-off date through your bank, CSC or the portal.\n"
                "- Kisan Credit Card (KCC): short-term farm credit at concessional interest.\n"
                "- Soil Health Card: soil testing and nutrient advice from the agriculture department.\n"
                "- e-NAM: online platform linking mandis for price discovery."),
        unknown="I can help with weather, spraying time, prices, when to sell, which crop to grow, disease, soil, irrigation, profit and schemes. Try: 'Will it rain this week?' or 'When should I sell tomato?'",
        need_crop="Tell me which crop (for example tomato, maize, ragi) or select one on your farm profile.",
        rising="rising", falling="falling", steady="steady"),
    "kn": dict(
        greet="ನಮಸ್ಕಾರ! ನಾನು ನಿಮ್ಮ ಅಗ್ರೋಜೀನಿಯಸ್ ಕೃಷಿ ಸಹಾಯಕ. ಹವಾಮಾನ, ಸಿಂಪಡಣೆ ಸಮಯ, ಬೆಲೆ, ಯಾವಾಗ ಮಾರಾಟ, ಯಾವ ಬೆಳೆ, ರೋಗ, ಮಣ್ಣು, ನೀರಾವರಿ, ಲಾಭ ಅಥವಾ ಸರ್ಕಾರಿ ಯೋಜನೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ.",
        weather="{place}: ಮುಂದಿನ 14 ದಿನಗಳು - ಸರಾಸರಿ ಗರಿಷ್ಠ {tmax} °C, ಸುಮಾರು {rain} ಮಿಮೀ ಮಳೆ ({rainy} ಮಳೆ ದಿನಗಳು). {alert}",
        no_alert="ಈಗ ಯಾವುದೇ ದೊಡ್ಡ ಹವಾಮಾನ ಎಚ್ಚರಿಕೆ ಇಲ್ಲ.", alert="ಮುಖ್ಯ ಎಚ್ಚರಿಕೆ: {title} - {text}",
        spray="ಸಿಂಪಡಣೆ: {reason}", spray_when="ಸಿಂಪಡಣೆಗೆ ಉತ್ತಮ ದಿನ: {date}. ",
        price="{crop}: ಈಗ ಕ್ವಿಂಟಲ್‌ಗೆ ಸುಮಾರು ₹{now}. ಮುಂದಿನ 4 ವಾರಗಳಲ್ಲಿ {chg}% ({trend}). ಮೂಲ: {src}.",
        price_all="ಶೀಘ್ರದಲ್ಲೇ ಬೆಲೆ ಏರುವ ಸಾಧ್ಯತೆ: {up}. ಇಳಿಯುವ ಸಾಧ್ಯತೆ: {down}. ವಿವರಕ್ಕೆ ಬೆಳೆಯ ಹೆಸರು ಹೇಳಿ.",
        sell="{crop}: {text}",
        crop="{place}ಗೆ ಈಗ ಉತ್ತಮ ಆಯ್ಕೆಗಳು (ಅಪಾಯ ಸರಿಹೊಂದಿಸಿದ ಲಾಭ ಅಂದಾಜು): {list}. ಹೆಚ್ಚು ನಿಖರತೆಗೆ ಮಣ್ಣು ವಿಶ್ಲೇಷಣೆಯಲ್ಲಿ ನಿಮ್ಮ ಮಣ್ಣು ಪರೀಕ್ಷಾ ವರದಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        profit="{place}ನಲ್ಲಿ {area} ಎಕರೆ {crop}ಗೆ ಮಾದರಿ ಅಂದಾಜು ಸುಮಾರು ₹{net} ಲಾಭ (ಖರ್ಚು ₹{cost}, ಆದಾಯ ₹{rev}). ನಿಮ್ಮ ಸ್ವಂತ ಖರ್ಚಿನೊಂದಿಗೆ ಲಾಭ ಕ್ಯಾಲ್ಕುಲೇಟರ್ ಬಳಸಿ.",
        disease="ರೋಗ ಸಮಸ್ಯೆಗೆ ರೋಗ ಪತ್ತೆ ವಿಭಾಗ ತೆರೆದು ಎಲೆಯ ಸ್ಪಷ್ಟ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ. ಈ ನಡುವೆ: ಹೆಚ್ಚು ಹಾನಿಯಾದ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ, ಎಲೆ ಒದ್ದೆ ಮಾಡಬೇಡಿ, ಸಿಂಪಡಿಸುವ ಮೊದಲು ಸ್ಥಳೀಯ KVK / ಕೃಷಿ ಅಧಿಕಾರಿಯಿಂದ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.",
        soil="ಸರ್ಕಾರಿ ಅಥವಾ ಖಾಸಗಿ ಪ್ರಯೋಗಾಲಯದಲ್ಲಿ ಮಣ್ಣು ಪರೀಕ್ಷೆ ಮಾಡಿಸಿ, ವರದಿಯನ್ನು ಮಣ್ಣು ವಿಶ್ಲೇಷಣೆಯಲ್ಲಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ. ಈ ನಡುವೆ: ಕಾಂಪೋಸ್ಟ್ ಅಥವಾ ತಿಪ್ಪೆ ಗೊಬ್ಬರ ಹಾಕಿ, ಪರೀಕ್ಷೆ ಇಲ್ಲದೆ ಹೆಚ್ಚು ರಾಸಾಯನಿಕ ಗೊಬ್ಬರ ಹಾಕಬೇಡಿ.",
        irr_dry="ಮುಂದಿನ 14 ದಿನಗಳಲ್ಲಿ {dry} ಒಣ ದಿನಗಳ ಮುನ್ಸೂಚನೆ ಇದೆ. ಸೂಕ್ಷ್ಮ ಹಂತಗಳಿಗೆ ನೀರಾವರಿ ಯೋಜಿಸಿ ಮತ್ತು ಮಲ್ಚ್ ಬಳಸಿ.",
        irr="ಬೆಳೆ ಹಂತ ಮತ್ತು ಮಣ್ಣಿನ ತೇವಾಂಶದ ಪ್ರಕಾರ ನೀರು ಹಾಯಿಸಿ: ಮರಳು ಮಣ್ಣಿಗೆ ಕಡಿಮೆ ಪ್ರಮಾಣದಲ್ಲಿ ಹೆಚ್ಚು ಬಾರಿ, ಕಪ್ಪು ಮಣ್ಣಿನಲ್ಲಿ ನೀರು ನಿಲ್ಲದಂತೆ ನೋಡಿ, ಬೆಳಗ್ಗೆ ಅಥವಾ ಸಂಜೆ ನೀರು ಹಾಯಿಸಿ, ಮಲ್ಚ್ ಅಥವಾ ಹನಿ ನೀರಾವರಿ ಬಳಸಿ.",
        scheme=("ಸಾಮಾನ್ಯ ಯೋಜನೆಗಳು (ವಿವರ ಬದಲಾಗಬಹುದು - ಅಧಿಕೃತ ಪೋರ್ಟಲ್ ಅಥವಾ ರೈತ ಸಂಪರ್ಕ ಕೇಂದ್ರ / ಬ್ಯಾಂಕ್‌ನಲ್ಲಿ ಖಚಿತಪಡಿಸಿ):\n"
                "- ಪಿಎಂ-ಕಿಸಾನ್: ಅರ್ಹ ರೈತ ಕುಟುಂಬಗಳಿಗೆ ವರ್ಷಕ್ಕೆ ₹6,000 (ಮೂರು ಕಂತುಗಳಲ್ಲಿ).\n"
                "- ಪಿಎಂಎಫ್‌ಬಿವೈ (ಬೆಳೆ ವಿಮೆ): ನೈಸರ್ಗಿಕ ವಿಕೋಪ, ಕೀಟ, ರೋಗದಿಂದ ಇಳುವರಿ ನಷ್ಟಕ್ಕೆ ರಕ್ಷಣೆ; ಕೊನೆಯ ದಿನಾಂಕದ ಮೊದಲು ನೋಂದಾಯಿಸಿ.\n"
                "- ಕಿಸಾನ್ ಕ್ರೆಡಿಟ್ ಕಾರ್ಡ್: ಕಡಿಮೆ ಬಡ್ಡಿಯ ಕೃಷಿ ಸಾಲ.\n"
                "- ಮಣ್ಣು ಆರೋಗ್ಯ ಕಾರ್ಡ್: ಕೃಷಿ ಇಲಾಖೆಯಿಂದ ಮಣ್ಣು ಪರೀಕ್ಷೆ ಮತ್ತು ಸಲಹೆ.\n"
                "- ಇ-ನಾಮ್: ಮಂಡಿಗಳನ್ನು ಜೋಡಿಸುವ ಆನ್‌ಲೈನ್ ಮಾರುಕಟ್ಟೆ."),
        unknown="ನಾನು ಹವಾಮಾನ, ಸಿಂಪಡಣೆ ಸಮಯ, ಬೆಲೆ, ಮಾರಾಟ ಸಮಯ, ಬೆಳೆ ಆಯ್ಕೆ, ರೋಗ, ಮಣ್ಣು, ನೀರಾವರಿ, ಲಾಭ ಮತ್ತು ಯೋಜನೆಗಳ ಬಗ್ಗೆ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ಉದಾ: 'ಈ ವಾರ ಮಳೆ ಬರುತ್ತದೆಯೇ?'",
        need_crop="ಯಾವ ಬೆಳೆ (ಉದಾ: ಟೊಮೇಟೊ, ಮೆಕ್ಕೆಜೋಳ, ರಾಗಿ) ಎಂದು ಹೇಳಿ ಅಥವಾ ನಿಮ್ಮ ಹೊಲದ ಪ್ರೊಫೈಲ್‌ನಲ್ಲಿ ಆರಿಸಿ.",
        rising="ಏರಿಕೆ", falling="ಇಳಿಕೆ", steady="ಸ್ಥಿರ"),
    "hi": dict(
        greet="नमस्ते! मैं आपका एग्रोजीनियस खेती सहायक हूँ। मौसम, छिड़काव का समय, भाव, कब बेचें, कौन सी फसल, रोग, मिट्टी, सिंचाई, मुनाफ़ा या सरकारी योजनाओं के बारे में पूछें।",
        weather="{place}: अगले 14 दिन - औसत अधिकतम {tmax} °C, लगभग {rain} मिमी बारिश ({rainy} बारिश के दिन)। {alert}",
        no_alert="अभी कोई बड़ी मौसम चेतावनी नहीं है।", alert="मुख्य चेतावनी: {title} - {text}",
        spray="छिड़काव: {reason}", spray_when="छिड़काव के लिए सबसे अच्छा दिन: {date}। ",
        price="{crop}: अभी लगभग ₹{now} प्रति क्विंटल। अगले 4 हफ़्तों में {chg}% ({trend})। स्रोत: {src}।",
        price_all="जल्द भाव बढ़ने की संभावना: {up}। घटने की संभावना: {down}। विवरण के लिए फसल का नाम बताएँ।",
        sell="{crop}: {text}",
        crop="{place} के लिए अभी सबसे अच्छे विकल्प (जोखिम-समायोजित मुनाफ़ा अनुमान): {list}। ज़्यादा सटीक सलाह के लिए मिट्टी विश्लेषण में अपनी मिट्टी जाँच रिपोर्ट अपलोड करें।",
        profit="{place} में {area} एकड़ {crop} के लिए मॉडल अनुमान लगभग ₹{net} मुनाफ़ा (खर्च ₹{cost}, आय ₹{rev})। बेहतर संख्या के लिए अपने खर्च के साथ मुनाफ़ा कैलकुलेटर इस्तेमाल करें।",
        disease="रोग की समस्या के लिए रोग पहचान खोलकर पत्ती की साफ़ फ़ोटो अपलोड करें। तब तक: ज़्यादा प्रभावित पत्तियाँ हटाएँ, पत्तियों को गीला न करें, और छिड़काव से पहले KVK / कृषि अधिकारी से पुष्टि करें।",
        soil="सरकारी या निजी प्रयोगशाला में मिट्टी की जाँच कराएँ और रिपोर्ट मिट्टी विश्लेषण में अपलोड करें। तब तक: कंपोस्ट या गोबर की खाद डालें और बिना जाँच भारी रासायनिक खाद न डालें।",
        irr_dry="अगले 14 दिनों में {dry} सूखे दिनों का अनुमान है। संवेदनशील अवस्थाओं के लिए सिंचाई की योजना बनाएँ और मल्चिंग करें।",
        irr="फसल की अवस्था और मिट्टी की नमी के अनुसार सिंचाई करें: रेतीली मिट्टी में हल्की और बार-बार, काली मिट्टी में जलभराव से बचें, सुबह या शाम सिंचाई करें, मल्च या ड्रिप से पानी बचाएँ।",
        scheme=("आम योजनाएँ (विवरण बदल सकते हैं - आधिकारिक पोर्टल या रैयत संपर्क केंद्र / बैंक से पुष्टि करें):\n"
                "- पीएम-किसान: पात्र किसान परिवारों को ₹6,000 प्रति वर्ष (तीन किस्तों में)।\n"
                "- पीएमएफबीवाई (फसल बीमा): प्राकृतिक आपदा, कीट और रोग से उपज नुकसान पर सुरक्षा; अंतिम तिथि से पहले नामांकन करें।\n"
                "- किसान क्रेडिट कार्ड: कम ब्याज पर खेती का अल्पकालिक ऋण।\n"
                "- मृदा स्वास्थ्य कार्ड: कृषि विभाग से मिट्टी जाँच और पोषक सलाह।\n"
                "- ई-नाम: मंडियों को जोड़ने वाला ऑनलाइन प्लेटफ़ॉर्म।"),
        unknown="मैं मौसम, छिड़काव का समय, भाव, बेचने का समय, फसल चयन, रोग, मिट्टी, सिंचाई, मुनाफ़ा और योजनाओं में मदद कर सकता हूँ। जैसे: 'इस हफ़्ते बारिश होगी?'",
        need_crop="कौन सी फसल (जैसे टमाटर, मक्का, रागी) बताएँ या अपने खेत की प्रोफ़ाइल में चुनें।",
        rising="बढ़ता", falling="घटता", steady="स्थिर"),
}

CROP_WORDS = {  # extra spellings -> crop key
    "tomato": ["tomato", "tamatar", "ಟೊಮೇಟೊ", "ಟೊಮ್ಯಾಟೊ", "टमाटर"], "onion": ["onion", "pyaz", "ಈರುಳ್ಳಿ", "प्याज"],
    "paddy": ["paddy", "rice", "ಭತ್ತ", "ಅಕ್ಕಿ", "धान", "चावल"], "ragi": ["ragi", "finger millet", "ರಾಗಿ", "रागी"],
    "maize": ["maize", "corn", "ಮೆಕ್ಕೆಜೋಳ", "ಮೆಕ್ಕೆ ಜೋಳ", "मक्का"], "groundnut": ["groundnut", "peanut", "ಕಡಲೆಕಾಯಿ", "ಶೇಂಗಾ", "मूंगफली"],
    "jowar": ["jowar", "sorghum", "ಜೋಳ", "ज्वार"], "tur": ["tur", "toor", "pigeonpea", "red gram", "ತೊಗರಿ", "अरहर", "तुअर"],
    "sunflower": ["sunflower", "ಸೂರ್ಯಕಾಂತಿ", "सूरजमुखी"], "soybean": ["soybean", "soya", "ಸೋಯಾ", "सोयाबीन"],
    "cotton": ["cotton", "ಹತ್ತಿ", "कपास"], "bengalgram": ["chickpea", "bengal gram", "gram", "chana", "ಕಡಲೆ", "चना"],
    "greengram": ["green gram", "moong", "mung", "ಹೆಸರು", "मूंग"],
}


def _detect_intent(msg):
    m = " " + msg.lower() + " "
    scores = {k: sum(1 for w in ws if w in m) for k, ws in KEYWORDS.items()}
    if "when to sell" in m or ("sell" in m and "price" not in m):
        scores["sell"] += 2
    best = max(PRIORITY, key=lambda k: (scores[k], -PRIORITY.index(k)))
    return best if scores[best] > 0 else None


def _find_crop(msg, ctx_crop):
    m = msg.lower()
    for crop, words in CROP_WORDS.items():
        if any(w in m for w in words):
            return crop
    return ctx_crop if ctx_crop in CROPS else None


def _llm(message, lang, ctx):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    system = ("You are AgroGenius, a practical farming assistant for small farmers in Karnataka, India. Reply in the language of the farmer "
              f"(code: {lang}), in 4 sentences or fewer, in simple words. Never give exact pesticide or fertiliser doses; advise confirming with the "
              "local KVK or agriculture officer. If unsure, say so. Farmer context: " + json.dumps(ctx))
    body = json.dumps(dict(model=os.environ.get("ASSISTANT_MODEL", "claude-sonnet-5-5"), max_tokens=400, system=system,
                           messages=[dict(role="user", content=message[:800])])).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip() or None
    except Exception:
        return None


def reply(message, lang="en", district="Davanagere", crop=None, area=2.0):
    lang = lang if lang in T else "en"
    t = T[lang]
    district = district if district in CITIES else "Davanagere"
    message = (message or "").strip()[:500]
    if not message:
        return dict(reply=t["greet"], intent="greet", actions=[], source="rules")
    intent = _detect_intent(message)
    crop = _find_crop(message, crop)
    cname = lambda c: CROPS[c]["name"][lang]
    actions, text = [], None
    if intent == "greet":
        text = t["greet"]
    elif intent in ("weather", "spray"):
        w = get_weather(district)
        if intent == "spray":
            text = t["spray"].format(reason=(t["spray_when"].format(date=w["spray"]["date"]) if w["spray"]["date"] else "") + w["spray"]["reason"])
        else:
            al = w["alerts"][0] if w["alerts"] and w["alerts"][0]["level"] != "info" else None
            s = w["summary"]
            text = t["weather"].format(place=district, tmax=s["avg_tmax"], rain=s["total_rain"], rainy=s["rainy_days"],
                                       alert=t["alert"].format(title=al["title"], text=al["text"]) if al else t["no_alert"])
        actions = [dict(label=VIEW["weather"][lang], view="weather")]
    elif intent in ("price", "sell"):
        if crop is None and intent == "price":
            rows = intel.overview()["rows"]
            up = ", ".join(f"{r['name'][lang]} (+{r['fc_4w_pct']}%)" for r in rows[:3])
            down = ", ".join(f"{r['name'][lang]} ({r['fc_4w_pct']}%)" for r in rows[-2:])
            text = t["price_all"].format(up=up, down=down)
        elif crop is None:
            text = t["need_crop"]
        elif intent == "price":
            d = intel.crop_detail(crop)
            s = d["stats"]
            trend = {"up": t["rising"], "down": t["falling"], "flat": t["steady"]}[("up" if s["fc_4w_pct"] >= 3 else "down" if s["fc_4w_pct"] <= -3 else "flat")]
            text = t["price"].format(crop=cname(crop), now=f"{s['now']:,}", chg=s["fc_4w_pct"], trend=trend, src=d["source"])
        else:
            sell = profit.sell_advice(crop, CROPS[crop]["duration_weeks"])
            text = t["sell"].format(crop=cname(crop), text=advice.sell_text(lang, sell))
        actions = [dict(label=VIEW["market"][lang], view="market")]
    elif intent == "crop":
        rows = profit.recommend(district, area, 0.5, 6.7, True)[:3]
        text = t["crop"].format(place=district, list="; ".join(f"{i}. {CROPS[r['crop']]['name'][lang]} (Rs {round(r['p50']):,})" for i, r in enumerate(rows, 1)))
        actions = [dict(label=VIEW["crop"][lang], view="crop"), dict(label=VIEW["soil"][lang], view="soil")]
    elif intent == "profit":
        if crop is None:
            text = t["need_crop"]
        else:
            d = profitcalc.defaults(crop, district, area, True)
            r = profitcalc.calculate(dict(area=area, costs_per_acre=d["costs_per_acre"], yield_per_acre=d["yield_per_acre"]["p50"], price_per_q=d["price"]["at_harvest"]))
            text = t["profit"].format(area=area, crop=cname(crop), place=district, net=f"{r['net_profit']:,}", cost=f"{r['total_cost']:,}", rev=f"{r['revenue']:,}")
        actions = [dict(label=VIEW["profit"][lang], view="profit")]
    elif intent == "disease":
        text = t["disease"]; actions = [dict(label=VIEW["disease"][lang], view="disease")]
    elif intent == "soil":
        text = t["soil"]; actions = [dict(label=VIEW["soil"][lang], view="soil")]
    elif intent == "irrigation":
        dry = sum(1 for d in get_weather(district)["days"] if d["rain"] < 1)
        text = (t["irr_dry"].format(dry=dry) + " " if dry >= 7 else "") + t["irr"]
        actions = [dict(label=VIEW["weather"][lang], view="weather")]
    elif intent == "scheme":
        text = t["scheme"]
    if text is None:
        llm = _llm(message, lang, dict(district=district, crop=crop, area=area))
        if llm:
            return dict(reply=llm, intent="llm", actions=[], source="llm")
        text, intent = t["unknown"], "unknown"
    return dict(reply=text, intent=intent, actions=actions, source="rules")
