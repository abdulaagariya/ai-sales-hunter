"""Hand-written default message templates for the Demo Electronics profile.

Arabic: Modern Standard Arabic suitable for UAE business correspondence.
Hindi: polite, gender-neutral business Hindi (Devanagari).
Every follow-up and permission request includes an opt-out instruction (STOP).
"""

DEFAULT_PERMISSION_EN = (
    "Hello {business_name} team, this is {sender_name} from {company_name}, Dubai. "
    "We supply consumer electronics to businesses across the UAE. May we send you information "
    "about working together on WhatsApp? Reply YES to receive details, or STOP and we will not "
    "contact you again."
)

DEFAULT_LOCALIZED = {
    "ar": {
        "sales_intro": (
            "مرحباً فريق {business_name}، معكم {sender_name} من {company_name} في دبي. "
            "نحن نورّد الإلكترونيات الاستهلاكية للشركات في جميع أنحاء الإمارات، ونودّ أن نستكشف "
            "معكم فرصة تعاون قد تكون مفيدة لكم. هل يمكننا مشاركتكم مزيداً من التفاصيل؟"
        ),
        "followup": (
            "مرحباً فريق {business_name}، نتابع رسالتنا السابقة من {sender_name} في {company_name}. "
            "يسعدنا تزويدكم بمزيد من المعلومات متى شئتم. إذا كنتم لا ترغبون في تلقي رسائل منا، "
            "يُرجى الرد بكلمة STOP."
        ),
        "permission_request": (
            "مرحباً فريق {business_name}، معكم {sender_name} من {company_name} في دبي. "
            "هل تسمحون لنا بإرسال معلومات عن منتجاتنا وفرص التعاون عبر واتساب؟ "
            "يُرجى الرد بكلمة «نعم» للموافقة، أو STOP إذا كنتم لا ترغبون في التواصل."
        ),
    },
    "hi": {
        "sales_intro": (
            "नमस्ते {business_name} टीम, यह दुबई से {company_name} है। हम यूएई में व्यवसायों को "
            "इलेक्ट्रॉनिक्स उत्पाद सप्लाई करते हैं। क्या हम आपको और जानकारी भेज सकते हैं? "
            "संदेश न चाहें तो STOP लिखें।"
        ),
        "followup": (
            "नमस्ते {business_name} टीम, {company_name} की ओर से हम अपने पिछले संदेश की याद "
            "दिलाना चाहते थे। अगर आप जानकारी चाहें, तो बस जवाब दें। संदेश न चाहें तो STOP लिखें।"
        ),
        "permission_request": (
            "नमस्ते {business_name} टीम, यह दुबई स्थित {company_name} से {sender_name} हैं। "
            "क्या हम आपको व्हाट्सएप पर अपने उत्पादों और साझेदारी के अवसरों की जानकारी भेज सकते हैं? "
            "सहमति के लिए 'हाँ' लिखें, या STOP लिखें और हम आपसे दोबारा संपर्क नहीं करेंगे।"
        ),
    },
}


# Previous Demo Electronics Hindi defaults: replaced on upgrade only if never edited.
OLD_DEFAULT_HI = {
    "sales_intro": (
        "नमस्ते {business_name} टीम, यह संदेश दुबई स्थित {company_name} की ओर से "
        "{sender_name} भेज रहे हैं। हम पूरे यूएई में व्यवसायों को कंज़्यूमर इलेक्ट्रॉनिक्स की "
        "आपूर्ति करते हैं और आपके साथ साझेदारी की संभावना पर बात करना चाहेंगे। "
        "क्या हम आपको और जानकारी भेज सकते हैं?"
    ),
    "followup": (
        "नमस्ते {business_name} टीम, {company_name} की ओर से {sender_name} के पिछले संदेश के "
        "संदर्भ में यह एक छोटा-सा अनुस्मारक है। अगर आप और जानकारी चाहते हैं, तो कृपया बताएँ। "
        "अगर आप हमसे संदेश नहीं पाना चाहते, तो STOP लिखकर जवाब दें।"
    ),
}

# Generic, claim-free templates any client can start from (Message Templates -> "Use recommended").
RECOMMENDED_TEMPLATES = {
    "en": {
        "sales_intro": (
            "Hello {business_name} team, this is {sender_name} from {company_name}. We would like to "
            "explore whether working together could be useful for you. May we share more details? "
            "Reply STOP to opt out."),
        "followup": (
            "Hello {business_name} team, a short follow-up to our earlier message from "
            "{company_name}. If you would like more information, just reply. Reply STOP to opt out."),
        "permission_request": (
            "Hello {business_name} team, this is {sender_name} from {company_name}. May we send you "
            "business information on WhatsApp? Reply YES to agree, or STOP and we will not contact "
            "you again."),
    },
    "ar": {
        "sales_intro": (
            "مرحباً فريق {business_name}، معكم {sender_name} من {company_name}. نودّ أن نستكشف معكم "
            "فرصة تعاون قد تكون مفيدة لكم. هل يمكننا مشاركتكم مزيداً من التفاصيل؟ "
            "للتوقف عن تلقي الرسائل، يُرجى الرد بكلمة STOP."),
        "followup": (
            "مرحباً فريق {business_name}، نتابع رسالتنا السابقة من {company_name}. إذا رغبتم في مزيد "
            "من المعلومات، يكفي الرد على هذه الرسالة. للتوقف عن تلقي الرسائل، يُرجى الرد بكلمة STOP."),
        "permission_request": (
            "مرحباً فريق {business_name}، معكم {sender_name} من {company_name}. هل تسمحون لنا بإرسال "
            "معلومات تجارية عبر واتساب؟ يُرجى الرد بكلمة «نعم» للموافقة، أو STOP إذا كنتم لا ترغبون "
            "في التواصل."),
    },
    "hi": {
        "sales_intro": (
            "नमस्ते {business_name} टीम, यह {company_name} की ओर से संदेश है। हम आपके साथ काम करने "
            "की संभावना पर बात करना चाहेंगे। क्या हम आपको और जानकारी भेज सकते हैं? "
            "संदेश न चाहें तो STOP लिखें।"),
        "followup": (
            "नमस्ते {business_name} टीम, {company_name} की ओर से हम अपने पिछले संदेश की याद "
            "दिलाना चाहते थे। अगर आप जानकारी चाहें, तो बस जवाब दें। संदेश न चाहें तो STOP लिखें।"),
        "permission_request": (
            "नमस्ते {business_name} टीम, यह {company_name} है। क्या हम आपको व्हाट्सएप पर व्यावसायिक "
            "जानकारी भेज सकते हैं? सहमति के लिए 'हाँ' लिखें, या STOP लिखें और हम दोबारा संपर्क "
            "नहीं करेंगे।"),
    },
}
