"""Localised (English / Kannada / Hindi) advice text.
NOTE: Kannada/Hindi strings should be reviewed by a native speaker / agri officer."""

RISK = {"en": ["Low", "Medium", "High"], "kn": ["ಕಡಿಮೆ", "ಮಧ್ಯಮ", "ಹೆಚ್ಚು"], "hi": ["कम", "मध्यम", "ज़्यादा"]}

DISEASE = {
    "healthy": dict(
        name=dict(en="Healthy leaf", kn="ಆರೋಗ್ಯಕರ ಎಲೆ", hi="स्वस्थ पत्ती"),
        action=dict(en="No disease signs found. Keep monitoring every 3-4 days.",
                    kn="ರೋಗದ ಲಕ್ಷಣಗಳಿಲ್ಲ. ಪ್ರತಿ 3-4 ದಿನಕ್ಕೊಮ್ಮೆ ಗಮನಿಸುತ್ತಿರಿ.",
                    hi="रोग के लक्षण नहीं मिले। हर 3-4 दिन में निगरानी करते रहें।")),
    "early_blight": dict(
        name=dict(en="Early blight", kn="ಆರಂಭಿಕ ಅಂಗಮಾರಿ ರೋಗ", hi="अगेती झुलसा"),
        action=dict(en="Remove infected lower leaves, spray a protectant fungicide (e.g. mancozeb) as per label, avoid overhead irrigation.",
                    kn="ರೋಗಪೀಡಿತ ಕೆಳಗಿನ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ, ಲೇಬಲ್ ಪ್ರಕಾರ ಶಿಲೀಂಧ್ರನಾಶಕ (ಉದಾ. ಮ್ಯಾಂಕೋಜೆಬ್) ಸಿಂಪಡಿಸಿ, ಮೇಲಿನಿಂದ ನೀರು ಹಾಯಿಸಬೇಡಿ.",
                    hi="संक्रमित निचली पत्तियाँ हटाएँ, लेबल के अनुसार फफूंदनाशक (जैसे मैंकोज़ेब) छिड़कें, ऊपर से सिंचाई न करें।")),
    "late_blight": dict(
        name=dict(en="Late blight", kn="ಲೇಟ್ ಬ್ಲೈಟ್ (ತಡವಾದ ಅಂಗಮಾರಿ)", hi="पछेती झुलसा"),
        action=dict(en="Act fast: remove infected plants, spray a recommended fungicide per label, improve drainage. Spreads quickly in cool, wet weather.",
                    kn="ತಕ್ಷಣ ಕ್ರಮ ಕೈಗೊಳ್ಳಿ: ರೋಗಪೀಡಿತ ಗಿಡಗಳನ್ನು ತೆಗೆಯಿರಿ, ಶಿಫಾರಸು ಮಾಡಿದ ಶಿಲೀಂಧ್ರನಾಶಕ ಸಿಂಪಡಿಸಿ, ನೀರು ಹರಿದುಹೋಗುವ ವ್ಯವಸ್ಥೆ ಸುಧಾರಿಸಿ.",
                    hi="तुरंत कार्रवाई करें: संक्रमित पौधे हटाएँ, अनुशंसित फफूंदनाशक लेबल के अनुसार छिड़कें, जल निकासी सुधारें।")),
    "bacterial_spot": dict(
        name=dict(en="Bacterial spot", kn="ಬ್ಯಾಕ್ಟೀರಿಯಾ ಚುಕ್ಕೆ ರೋಗ", hi="जीवाणु धब्बा रोग"),
        action=dict(en="Use a copper-based bactericide per label, avoid working in wet fields, use clean seed.",
                    kn="ಲೇಬಲ್ ಪ್ರಕಾರ ತಾಮ್ರ ಆಧಾರಿತ ಔಷಧ ಬಳಸಿ, ಒದ್ದೆ ಹೊಲದಲ್ಲಿ ಕೆಲಸ ಮಾಡಬೇಡಿ, ಶುದ್ಧ ಬೀಜ ಬಳಸಿ.",
                    hi="लेबल के अनुसार कॉपर-आधारित दवा का उपयोग करें, गीले खेत में काम न करें, साफ़ बीज इस्तेमाल करें।")),
    "curl_virus": dict(
        name=dict(en="Leaf curl virus", kn="ಎಲೆ ಸುರುಳಿ ವೈರಸ್", hi="पत्ती मोड़क विषाणु"),
        action=dict(en="Control whiteflies (yellow sticky traps, recommended insecticide), remove infected plants, prefer resistant varieties.",
                    kn="ಬಿಳಿ ನೊಣ ನಿಯಂತ್ರಿಸಿ (ಹಳದಿ ಅಂಟು ಬಲೆ), ರೋಗಪೀಡಿತ ಗಿಡ ತೆಗೆಯಿರಿ, ನಿರೋಧಕ ತಳಿ ಆಯ್ಕೆ ಮಾಡಿ.",
                    hi="सफ़ेद मक्खी नियंत्रित करें (पीले चिपचिपे जाल), संक्रमित पौधे हटाएँ, प्रतिरोधी किस्में चुनें।")),
    "rust": dict(
        name=dict(en="Rust", kn="ತುಕ್ಕು ರೋಗ", hi="रतुआ (रस्ट)"),
        action=dict(en="Apply a recommended fungicide at the first pustule stage; choose resistant hybrids next season.",
                    kn="ಮೊದಲ ಹಂತದಲ್ಲೇ ಶಿಫಾರಸು ಮಾಡಿದ ಶಿಲೀಂಧ್ರನಾಶಕ ಸಿಂಪಡಿಸಿ; ಮುಂದಿನ ಬಾರಿ ನಿರೋಧಕ ತಳಿ ಬಳಸಿ.",
                    hi="शुरुआती चरण में अनुशंसित फफूंदनाशक छिड़कें; अगले मौसम में प्रतिरोधी किस्में चुनें।")),
    "leaf_spot": dict(
        name=dict(en="Leaf spot / blight-type symptoms", kn="ಎಲೆ ಚುಕ್ಕೆ / ಅಂಗಮಾರಿ ಲಕ್ಷಣ", hi="पत्ती धब्बा / झुलसा जैसे लक्षण"),
        action=dict(en="Remove badly spotted leaves, avoid wetting foliage, and show the leaf to your local KVK / agriculture officer to confirm before spraying.",
                    kn="ಹೆಚ್ಚು ಚುಕ್ಕೆ ಇರುವ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ, ಎಲೆ ಒದ್ದೆ ಮಾಡಬೇಡಿ, ಸಿಂಪಡಿಸುವ ಮೊದಲು ಸ್ಥಳೀಯ ಕೃಷಿ ಅಧಿಕಾರಿ/KVK ಯಿಂದ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.",
                    hi="ज़्यादा धब्बों वाली पत्तियाँ हटाएँ, पत्तियों को गीला न करें, छिड़काव से पहले स्थानीय KVK / कृषि अधिकारी से पुष्टि करें।")),
    "yellowing": dict(
        name=dict(en="Yellowing (nutrient / water / virus stress)", kn="ಹಳದಿ ಬಣ್ಣ (ಪೋಷಕಾಂಶ/ನೀರು/ವೈರಸ್ ಒತ್ತಡ)", hi="पीलापन (पोषक तत्व/पानी/विषाणु तनाव)"),
        action=dict(en="Check soil moisture and nutrition (nitrogen, zinc), look for sucking pests, and consult your local agriculture officer.",
                    kn="ಮಣ್ಣಿನ ತೇವಾಂಶ ಮತ್ತು ಪೋಷಕಾಂಶ (ಸಾರಜನಕ, ಸತು) ಪರಿಶೀಲಿಸಿ, ರಸ ಹೀರುವ ಕೀಟ ನೋಡಿ, ಸ್ಥಳೀಯ ಕೃಷಿ ಅಧಿಕಾರಿಯನ್ನು ಸಂಪರ್ಕಿಸಿ.",
                    hi="मिट्टी की नमी और पोषण (नाइट्रोजन, ज़िंक) जाँचें, रस चूसक कीट देखें, स्थानीय कृषि अधिकारी से सलाह लें।")),
}

T = {
    "en": dict(sell="Sell at harvest.", hold="Hold for {n} week(s) for a better price (about Rs {gain} more per quintal).",
               treat_yes="Treat now: it raises expected profit.", treat_no="Treatment not needed right now.",
               summary="{crop}: loss risk {risk}. Expected profit about Rs {profit}. {sell}"),
    "kn": dict(sell="ಕಟಾವಿನ ಸಮಯದಲ್ಲೇ ಮಾರಾಟ ಮಾಡಿ.",
               hold="ಉತ್ತಮ ಬೆಲೆಗಾಗಿ {n} ವಾರ ಕಾಯಿರಿ (ಕ್ವಿಂಟಲ್‌ಗೆ ಸುಮಾರು ₹{gain} ಹೆಚ್ಚು).",
               treat_yes="ಈಗಲೇ ಚಿಕಿತ್ಸೆ ಮಾಡಿ — ಲಾಭ ಹೆಚ್ಚಾಗುತ್ತದೆ.", treat_no="ಈಗ ಚಿಕಿತ್ಸೆ ಅಗತ್ಯವಿಲ್ಲ.",
               summary="{crop}: ನಷ್ಟದ ಅಪಾಯ {risk}. ನಿರೀಕ್ಷಿತ ಲಾಭ ಸುಮಾರು ₹{profit}. {sell}"),
    "hi": dict(sell="फसल कटाई पर ही बेचें।", hold="बेहतर भाव के लिए {n} हफ़्ते रुकें (लगभग ₹{gain} प्रति क्विंटल ज़्यादा)।",
               treat_yes="अभी उपचार करें — मुनाफ़ा बढ़ेगा।", treat_no="अभी उपचार की ज़रूरत नहीं।",
               summary="{crop}: नुकसान का जोखिम {risk}। अनुमानित मुनाफ़ा लगभग ₹{profit}। {sell}"),
}


def risk_level(p):
    return 0 if p < 0.2 else (1 if p < 0.4 else 2)


def fmt_inr(x):
    x = int(round(x))
    return ("-" if x < 0 else "") + f"{abs(x):,}"


def sell_text(lang, sell):
    t = T[lang]
    if sell["action"] == "hold":
        return t["hold"].format(n=sell["wait_weeks"], gain=fmt_inr(sell["gain_per_quintal"]))
    return t["sell"]


def build_summary(lang, crop_name, risk_p, profit_p50, sell):
    t = T[lang]
    return t["summary"].format(crop=crop_name, risk=RISK[lang][risk_level(risk_p)],
                               profit=fmt_inr(profit_p50), sell=sell_text(lang, sell))
