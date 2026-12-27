"""Deterministic multilingual reply templates; no model-generated free text is sent."""

from types import MappingProxyType

from app.domain.conversation import SupportedLanguage
from app.services.conversations.engine import ReplyTemplate

_TRANSLATIONS = {
    SupportedLanguage.ENGLISH: {
        ReplyTemplate.NONE: "",
        ReplyTemplate.OPT_OUT_ACKNOWLEDGEMENT_PENDING: "We will stop further messages. Your request is recorded; any separate delivery-system update will be confirmed only after acknowledgement.",
        ReplyTemplate.HUMAN_HANDOFF: "I’ll ask our support team to review this and help you.",
        ReplyTemplate.ADDRESS_BLOCKED_HANDOFF: "For your privacy, please do not share address details in this chat. Our support team will review your delivery safely.",
        ReplyTemplate.ASK_LANGUAGE_PREFERENCE: "Which language would you prefer: English, Hindi, Hinglish, or Tamil?",
        ReplyTemplate.ASK_AVAILABILITY: "When would you be available to receive the delivery?",
        ReplyTemplate.ASK_REATTEMPT_DATE: "Which date would work for another delivery attempt? Please choose today through the next three days, excluding Sunday.",
        ReplyTemplate.ASK_REATTEMPT_SLOT: "Which time slot would work: morning, afternoon, or evening?",
        ReplyTemplate.CONFIRM_REATTEMPT: "Please confirm the selected delivery date and time slot before we proceed.",
        ReplyTemplate.ASK_ADDRESS_LINE1: "Please share the house or flat number and street name.",
        ReplyTemplate.ASK_LANDMARK: "Please share a nearby landmark.",
        ReplyTemplate.ASK_CITY: "Please confirm the city.",
        ReplyTemplate.ASK_PINCODE: "Please share the six-digit delivery pincode.",
        ReplyTemplate.CONFIRM_ADDRESS_CORRECTION: "Please confirm that the address details you provided are correct before we proceed.",
        ReplyTemplate.ASK_PREPAID_CHOICE: "Would you like to choose the prepaid option? There is no discount or pressure to choose it.",
        ReplyTemplate.CONFIRM_PREPAID: "Please confirm that you want to switch this shipment to prepaid. Payment remains pending until verified.",
        ReplyTemplate.CLARIFY_REFUSAL: "Did you mean to refuse this delivery, or was that a mistake? We will not request a return without clear confirmation.",
        ReplyTemplate.CONFIRM_RTO: "Please confirm clearly that you want this shipment returned to the sender.",
        ReplyTemplate.REMINDER: "Just checking in: would you still like help with this delivery? You can reply here when convenient.",
        ReplyTemplate.POLITE_CLOSE: "Thank you for your time. Please contact support if you need further help.",
        ReplyTemplate.SAFE_REDIRECT: "I can help with this delivery issue. What would you like to know about the delivery?",
    },
    SupportedLanguage.HINDI: {
        ReplyTemplate.NONE: "",
        ReplyTemplate.OPT_OUT_ACKNOWLEDGEMENT_PENDING: "हम आगे के संदेश रोक रहे हैं। आपका अनुरोध दर्ज कर लिया गया है; डिलीवरी सिस्टम से पुष्टि मिलने के बाद ही अलग से अपडेट देंगे।",
        ReplyTemplate.HUMAN_HANDOFF: "मैं आपकी समस्या हमारी सहायता टीम तक पहुँचाऊँगा/पहुँचाऊँगी ताकि वे मदद कर सकें।",
        ReplyTemplate.ADDRESS_BLOCKED_HANDOFF: "आपकी गोपनीयता के लिए, कृपया इस चैट में पता साझा न करें। हमारी सहायता टीम आपकी डिलीवरी की सुरक्षित रूप से समीक्षा करेगी।",
        ReplyTemplate.ASK_LANGUAGE_PREFERENCE: "आप किस भाषा में बात करना चाहेंगे: अंग्रेज़ी, हिंदी, हिंग्लिश या तमिल?",
        ReplyTemplate.ASK_AVAILABILITY: "डिलीवरी लेने के लिए आप कब उपलब्ध होंगे?",
        ReplyTemplate.ASK_REATTEMPT_DATE: "दोबारा डिलीवरी के लिए कौन-सी तारीख ठीक रहेगी? आज से अगले तीन दिनों में चुनें; रविवार उपलब्ध नहीं है।",
        ReplyTemplate.ASK_REATTEMPT_SLOT: "कौन-सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        ReplyTemplate.CONFIRM_REATTEMPT: "आगे बढ़ने से पहले कृपया चुनी हुई तारीख और समय की पुष्टि करें।",
        ReplyTemplate.ASK_ADDRESS_LINE1: "कृपया मकान/फ्लैट नंबर और सड़क का नाम बताएं।",
        ReplyTemplate.ASK_LANDMARK: "कृपया पास का कोई पहचान चिन्ह बताएं।",
        ReplyTemplate.ASK_CITY: "कृपया शहर की पुष्टि करें।",
        ReplyTemplate.ASK_PINCODE: "कृपया छह अंकों का डिलीवरी पिनकोड बताएं।",
        ReplyTemplate.CONFIRM_ADDRESS_CORRECTION: "आगे बढ़ने से पहले कृपया बताएं कि आपके दिए हुए पते की जानकारी सही है।",
        ReplyTemplate.ASK_PREPAID_CHOICE: "क्या आप प्रीपेड विकल्प चुनना चाहेंगे? इसे चुनने का कोई दबाव या छूट का वादा नहीं है।",
        ReplyTemplate.CONFIRM_PREPAID: "कृपया पुष्टि करें कि आप इस शिपमेंट को प्रीपेड करना चाहते हैं। सत्यापन होने तक भुगतान लंबित रहेगा।",
        ReplyTemplate.CLARIFY_REFUSAL: "क्या आप सच में डिलीवरी लेने से मना कर रहे हैं, या यह गलती से कहा गया था? स्पष्ट पुष्टि के बिना रिटर्न अनुरोध नहीं किया जाएगा।",
        ReplyTemplate.CONFIRM_RTO: "कृपया स्पष्ट रूप से पुष्टि करें कि आप इस शिपमेंट को भेजने वाले के पास वापस भेजना चाहते हैं।",
        ReplyTemplate.REMINDER: "बस याद दिला रहे हैं: क्या आपको अभी भी इस डिलीवरी में मदद चाहिए? सुविधा होने पर यहाँ जवाब दें।",
        ReplyTemplate.POLITE_CLOSE: "आपके समय के लिए धन्यवाद। आगे मदद चाहिए तो सहायता टीम से संपर्क करें।",
        ReplyTemplate.SAFE_REDIRECT: "मैं इस डिलीवरी से जुड़ी समस्या में मदद कर सकता/सकती हूँ। आप क्या जानना चाहेंगे?",
    },
    SupportedLanguage.HINGLISH: {
        ReplyTemplate.NONE: "",
        ReplyTemplate.OPT_OUT_ACKNOWLEDGEMENT_PENDING: "Hum aage ke messages rok rahe hain. Aapka request record ho gaya hai; delivery system se acknowledgement milne ke baad hi alag update denge.",
        ReplyTemplate.HUMAN_HANDOFF: "Main aapka issue support team ko review ke liye bhej raha/rahi hoon.",
        ReplyTemplate.ADDRESS_BLOCKED_HANDOFF: "Aapki privacy ke liye please is chat mein address details share na karein. Hamari support team aapki delivery ko safely review karegi.",
        ReplyTemplate.ASK_LANGUAGE_PREFERENCE: "Aap kis language mein baat karna pasand karenge: English, Hindi, Hinglish ya Tamil?",
        ReplyTemplate.ASK_AVAILABILITY: "Delivery receive karne ke liye aap kab available rahenge?",
        ReplyTemplate.ASK_REATTEMPT_DATE: "Dobara delivery ke liye kaunsi date theek rahegi? Aaj se agle 3 din mein choose karein; Sunday allowed nahi hai.",
        ReplyTemplate.ASK_REATTEMPT_SLOT: "Kaunsa time slot theek rahega: morning, afternoon ya evening?",
        ReplyTemplate.CONFIRM_REATTEMPT: "Aage badhne se pehle selected delivery date aur time slot confirm kar dein.",
        ReplyTemplate.ASK_ADDRESS_LINE1: "Please house/flat number aur street name share karein.",
        ReplyTemplate.ASK_LANDMARK: "Please koi nearby landmark batayein.",
        ReplyTemplate.ASK_CITY: "Please city confirm karein.",
        ReplyTemplate.ASK_PINCODE: "Please six-digit delivery pincode share karein.",
        ReplyTemplate.CONFIRM_ADDRESS_CORRECTION: "Aage badhne se pehle please confirm karein ki aapne jo address details di hain woh sahi hain.",
        ReplyTemplate.ASK_PREPAID_CHOICE: "Kya aap prepaid option choose karna chahenge? Iske liye koi pressure ya discount ka promise nahi hai.",
        ReplyTemplate.CONFIRM_PREPAID: "Please confirm karein ki aap shipment ko prepaid karna chahte hain. Verify hone tak payment pending rahega.",
        ReplyTemplate.CLARIFY_REFUSAL: "Kya aap sach mein delivery refuse karna chahte hain ya yeh galti se bola gaya tha? Clear confirmation ke bina return request nahi hoga.",
        ReplyTemplate.CONFIRM_RTO: "Please clearly confirm karein ki aap shipment sender ko return karna chahte hain.",
        ReplyTemplate.REMINDER: "Bas ek reminder: kya aapko abhi bhi delivery mein help chahiye? Jab convenient ho yahin reply karein.",
        ReplyTemplate.POLITE_CLOSE: "Aapke time ke liye thank you. Aur help chahiye toh support team se contact karein.",
        ReplyTemplate.SAFE_REDIRECT: "Main delivery se related issue mein help kar sakta/sakti hoon. Aap delivery ke baare mein kya jaana chahenge?",
    },
    SupportedLanguage.TAMIL: {
        ReplyTemplate.NONE: "",
        ReplyTemplate.OPT_OUT_ACKNOWLEDGEMENT_PENDING: "இனி வரும் செய்திகளை நிறுத்துகிறோம். உங்கள் கோரிக்கை பதிவு செய்யப்பட்டது; டெலிவரி அமைப்பின் உறுதிப்படுத்தல் கிடைத்த பிறகே தனியாகத் தெரிவிப்போம்.",
        ReplyTemplate.HUMAN_HANDOFF: "உங்கள் பிரச்சினையை எங்கள் உதவிக் குழுவிடம் அனுப்பி பரிசீலிக்கச் செய்கிறேன்.",
        ReplyTemplate.ADDRESS_BLOCKED_HANDOFF: "உங்கள் தனியுரிமைக்காக, இந்த உரையாடலில் முகவரி விவரங்களைப் பகிர வேண்டாம். எங்கள் ஆதரவுக் குழு உங்கள் டெலிவரியை பாதுகாப்பாக பரிசீலிக்கும்.",
        ReplyTemplate.ASK_LANGUAGE_PREFERENCE: "எந்த மொழியில் பேச விரும்புகிறீர்கள்: ஆங்கிலம், இந்தி, ஹிங்லிஷ் அல்லது தமிழ்?",
        ReplyTemplate.ASK_AVAILABILITY: "பார்சலைப் பெற நீங்கள் எப்போது தயாராக இருப்பீர்கள்?",
        ReplyTemplate.ASK_REATTEMPT_DATE: "மீண்டும் டெலிவரி செய்ய எந்த தேதி வசதியாக இருக்கும்? இன்று முதல் அடுத்த மூன்று நாட்களுக்குள் தேர்வு செய்யவும்; ஞாயிற்றுக்கிழமை அனுமதி இல்லை.",
        ReplyTemplate.ASK_REATTEMPT_SLOT: "எந்த நேரம் வசதியாக இருக்கும்: காலை, மதியம் அல்லது மாலை?",
        ReplyTemplate.CONFIRM_REATTEMPT: "தொடர்வதற்கு முன் தேர்ந்தெடுத்த தேதி மற்றும் நேரத்தை உறுதிப்படுத்தவும்.",
        ReplyTemplate.ASK_ADDRESS_LINE1: "வீட்டு அல்லது பிளாட் எண் மற்றும் தெருப் பெயரைப் பகிரவும்.",
        ReplyTemplate.ASK_LANDMARK: "அருகிலுள்ள அடையாள இடத்தைப் பகிரவும்.",
        ReplyTemplate.ASK_CITY: "நகரத்தை உறுதிப்படுத்தவும்.",
        ReplyTemplate.ASK_PINCODE: "ஆறு இலக்க டெலிவரி பின்கோடைப் பகிரவும்.",
        ReplyTemplate.CONFIRM_ADDRESS_CORRECTION: "தொடர்வதற்கு முன் நீங்கள் வழங்கிய முகவரி விவரங்கள் சரியானவை என்பதை உறுதிப்படுத்தவும்.",
        ReplyTemplate.ASK_PREPAID_CHOICE: "முன்பணம் செலுத்தும் விருப்பத்தைத் தேர்வு செய்ய விரும்புகிறீர்களா? இதைத் தேர்வு செய்ய எந்த அழுத்தமும் இல்லை; தள்ளுபடியும் வாக்குறுதி அளிக்கப்படவில்லை.",
        ReplyTemplate.CONFIRM_PREPAID: "இந்தப் பார்சலை முன்பணம் செலுத்தும் முறைக்கு மாற்ற விரும்புகிறீர்கள் என்பதை உறுதிப்படுத்தவும். சரிபார்க்கப்படும் வரை கட்டணம் நிலுவையில் இருக்கும்.",
        ReplyTemplate.CLARIFY_REFUSAL: "இந்த டெலிவரியை உண்மையாகவே மறுக்கிறீர்களா, அல்லது தவறுதலாகச் சொன்னீர்களா? தெளிவான உறுதிப்படுத்தல் இல்லாமல் திருப்பி அனுப்பும் கோரிக்கை செய்யப்படாது.",
        ReplyTemplate.CONFIRM_RTO: "இந்தப் பார்சலை அனுப்புநரிடம் திருப்பி அனுப்ப விரும்புகிறீர்கள் என்பதைத் தெளிவாக உறுதிப்படுத்தவும்.",
        ReplyTemplate.REMINDER: "ஒரு நினைவூட்டல்: இந்த டெலிவரிக்கு இன்னும் உதவி தேவையா? வசதியான போது இங்கே பதிலளிக்கவும்.",
        ReplyTemplate.POLITE_CLOSE: "உங்கள் நேரத்திற்கு நன்றி. மேலும் உதவி தேவைப்பட்டால் ஆதரவுக் குழுவைத் தொடர்புகொள்ளவும்.",
        ReplyTemplate.SAFE_REDIRECT: "இந்த டெலிவரி தொடர்பான பிரச்சினையில் உதவ முடியும். டெலிவரி குறித்து என்ன தெரிந்துகொள்ள விரும்புகிறீர்கள்?",
    },
}

TEMPLATES = MappingProxyType(
    {language: MappingProxyType(values) for language, values in _TRANSLATIONS.items()}
)


def render_reply(template: ReplyTemplate, language: SupportedLanguage) -> str:
    """Render an approved deterministic template; never interpolate raw model text."""

    try:
        return TEMPLATES[language][template]
    except KeyError as exc:
        raise ValueError("reply template or language is not supported") from exc
