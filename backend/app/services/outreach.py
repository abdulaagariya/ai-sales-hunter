"""Sales Proposal Writer + WhatsApp Outreach Manager (Version 1: manual sending).

Flow:  draft (template or local AI) -> optional human edit -> approve (required for AI drafts
that need review) -> prepare (consent & limits re-checked, click-to-chat / mailto link created,
chat opened by the user) -> user presses Send in WhatsApp -> user confirms "sent" -> reply
recorded (interested / not interested / opted out / permission granted).

Nothing is ever sent automatically and no WhatsApp Web automation is used.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import timedelta
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..enums import (
    AgentName, Channel, ConsentStatus, DraftPurpose, DraftStatus, FollowupStatus, Language,
    LeadStatus, LogLevel, MessageStatus,
)
from ..models import (
    Business, Client, ConsentRecord, Followup, Lead, OutreachDraft, OutreachMessage,
)
from .ai import AIError, OllamaClient, language_instruction, script_matches
from .app_settings import load_system_settings
from .clients import Messaging, ScoringRules, client_targeting
from .compliance import cancel_pending_followups, check_outreach, opt_out_business
from .logs import agent_log
from .normalize import InvalidContact, format_phone_international, normalize_phone

MAX_WHATSAPP_CHARS = 1500

PURPOSE_KIND = {
    DraftPurpose.FOLLOWUP: "followup",
    DraftPurpose.PERMISSION_REQUEST: "permission_request",
}
PURPOSE_TEXT = {
    DraftPurpose.WHOLESALE: "an introduction proposing a wholesale partnership",
    DraftPurpose.RETAIL: "an introduction proposing a retail partnership",
    DraftPurpose.BULK_ORDER: "an introduction offering to discuss bulk orders",
    DraftPurpose.SOURCING: "an introduction offering help with product sourcing",
    DraftPurpose.DISTRIBUTION: "an introduction about distribution opportunities",
    DraftPurpose.FOLLOWUP: "a polite, short follow-up to an earlier message that got no reply",
    DraftPurpose.PERMISSION_REQUEST: (
        "a short request for permission to send business information on WhatsApp. "
        "Do not include any offer details yet"),
}
OPT_OUT = {
    "en": "Reply STOP to opt out.",
    "ar": "للتوقف عن تلقي الرسائل، يُرجى الرد بكلمة STOP.",
    "hi": "संदेश बंद करवाने के लिए STOP लिखकर जवाब दें।",
}
EMAIL_SUBJECT = {
    "en": "{company_name}: partnership enquiry",
    "ar": "{company_name}: استفسار عن تعاون تجاري",
    "hi": "{company_name}: साझेदारी के संबंध में",
}
# Known AI spelling slips in place names, corrected automatically.
SPELLING_FIXES = {
    "hi": {"डुबई": "दुबई", "डबई": "दुबई", "दबई": "दुबई", "दुबाई": "दुबई"},
    "ar": {"الأوز": "القوز", "الاوز": "القوز", "دبى": "دبي"},
}

# Claims the writer must never make (any language).
_FORBIDDEN = [
    (re.compile(r"\bAED\b|\bUSD\b|\$\s?\d|درهم|दिरहम|₹", re.I), "mentions a price or currency"),
    (re.compile(r"\d+\s?%|percent|خصم|छूट|\bdiscount", re.I), "mentions a discount or percentage"),
    (re.compile(r"\bin stock\b|\bstock (is )?available|\bready stock|المخزون|स्टॉक", re.I),
     "makes a stock-availability claim"),
    (re.compile(r"authori[sz]ed\s+(?:[\w&-]+\s+){0,3}(dealer|distributor|reseller|partner|retailer|"
                r"seller|supplier|agent)|official\s+(?:[\w&-]+\s+){0,3}(distributor|partner|dealer|"
                r"reseller|supplier|agent)|وكيل\s+(?:\S+\s+){0,2}معتمد|موزع\s+(?:\S+\s+){0,2}معتمد|"
                r"अधिकृत", re.I),
     "claims an authorisation or official partnership"),
    (re.compile(r"\[[^\]]{1,40}\]|\{[a-z_]{2,30}\}"), "contains an unfilled placeholder"),
    (re.compile(r"\bfree of charge\b|\bfor free\b|\bguarantee[sd]?\b|lowest price|best price|"
                r"مجان|مضمون|मुफ़्त|मुफ्त|गारंटी", re.I),
     "makes a promise (free / guaranteed / best price)"),
    (re.compile(r"\b(leading|largest|biggest|number one|no\.? ?1|premier|top[- ]rated|"
                r"best[- ]in[- ]class|world[- ]class|unmatched)\b|#1|الرائد|رائدة|الأكبر|الأفضل|"
                r"أفضل|अग्रणी|सबसे बड़|सर्वश्रेष्ठ|नंबर वन", re.I),
     "uses an unprovable boast (leading / largest / best)"),
    (re.compile(r"we (work|partner|deal) with (many|several|numerous|leading|top|major)|"
                r"trusted by|clients include|نعمل مع (شركات|العديد)|कई कंपनियों के साथ काम", re.I),
     "makes a claim about other customers or partners"),
]
_FALSE_THANKS = re.compile(r"thank(s| you) for (your|the) (reply|response|message)|"
                           r"شكرا[ًً]? (لكم )?على (ردكم|رسالتكم)|आपके (संदेश|जवाब) के लिए धन्यवाद",
                           re.I)


class OutreachBlocked(Exception):
    def __init__(self, reasons: list[str], suggestion: str | None = None):
        super().__init__("; ".join(reasons))
        self.reasons = reasons
        self.suggestion = suggestion


# ---------------------------------------------------------------- helpers

def recipient_for(biz: Business, channel: str) -> tuple[str, str]:
    """(display value, normalized) of the primary published contact for the channel."""
    ctype = {"whatsapp": "whatsapp", "email": "email", "phone": "phone"}[channel]
    matching = [c for c in biz.contacts if c.contact_type == ctype]
    if not matching:
        label = {"whatsapp": "published WhatsApp number", "email": "business email",
                 "phone": "public phone number"}[channel]
        raise OutreachBlocked([f"This business has no {label}."])
    c = next((x for x in matching if x.is_primary), matching[0])
    display = format_phone_international(c.normalized_value) if ctype != "email" else c.normalized_value
    return display, c.normalized_value


ALSO_SENTENCE = {
    "en": "We can also supply {names} if useful. ",
    "ar": "يمكننا أيضاً توريد منتجات {names} عند الحاجة. ",
    "hi": "ज़रूरत हो तो हम {names} उत्पाद भी उपलब्ध करा सकते हैं। ",
}
_AND = {"en": " and ", "ar": " و", "hi": " और "}


def also_sentence(others: list[dict], language: str) -> str:
    names = [o["name"] for o in others][:2]
    if not names:
        return ""
    joined = names[0] if len(names) == 1 else names[0] + _AND.get(language, " and ") + names[1]
    return ALSO_SENTENCE.get(language, ALSO_SENTENCE["en"]).format(names=joined)


def template_values(client: Client, biz: Business, messaging: Messaging,
                    brand=None, others: list[dict] | None = None, language: str = "en") -> dict:
    labels = {c.key: c.label for c in client_targeting(client).categories}
    from .clients import client_brands
    all_brands = [b.name for b in client_brands(client)]
    if brand is not None:
        brand_name = brand.name
    elif len(all_brands) > 1:
        brand_name = ", ".join(all_brands[:-1]) + " and " + all_brands[-1]
    else:
        brand_name = all_brands[0] if all_brands else client.name
    statement = ""
    if brand is not None and brand.authorized_dealer and brand.dealer_statement:
        statement = brand.dealer_statement.strip() + " "
    return {"business_name": biz.name, "sender_name": messaging.sender_name,
            "company_name": client.name, "category": labels.get(biz.category, biz.category).lower(),
            "area": biz.area or biz.emirate or "", "brand": brand_name,
            "brand_statement": statement, "also_brands": also_sentence(others or [], language)}


def fill(template: str, values: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), template)


def whatsapp_url(number: str, text: str) -> str:
    """Official click-to-chat link: https://wa.me/<international digits>?text=<encoded>."""
    digits = normalize_phone(number)
    return f"https://wa.me/{digits}?text={quote(text, safe='')}"


def mailto_url(email: str, subject: str | None, body: str) -> str:
    parts = []
    if subject:
        parts.append("subject=" + quote(subject, safe=""))
    parts.append("body=" + quote(body, safe=""))
    return f"mailto:{email}?{'&'.join(parts)}"


def check_draft(text: str, language: str, facts_text: str, purpose: str | None = None,
                brand_keywords: list[str] | None = None,
                approved: list[str] | None = None) -> list[str]:
    """Flag invented claims. Wording the user approved in Settings > Brands is exempt."""
    for phrase in approved or []:
        if phrase and phrase.strip():
            text = text.replace(phrase.strip(), " ")
    warnings = []
    for pattern, label in _FORBIDDEN:
        if pattern.search(text):
            warnings.append(f"Draft {label}: please check and remove it.")
    if purpose == DraftPurpose.FOLLOWUP and _FALSE_THANKS.search(text):
        warnings.append("Follow-up thanks them for a reply, but they have not replied.")
    for brand in brand_keywords or []:
        if re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", text, re.I):
            warnings.append(f"Mentions the brand '{brand}': make sure no supply, partnership or "
                            "authorisation claim is implied.")
            break
    for num in set(re.findall(r"(?<![\w+])\d{2,}(?![\w])", text)):
        if num not in facts_text:
            warnings.append(f"Draft contains the number '{num}', which is not in the facts.")
    if language in ("ar", "hi") and not script_matches(text, language):
        warnings.append(f"Draft does not appear to be written in {'Arabic' if language == 'ar' else 'Hindi'}.")
    return warnings


def ensure_opt_out(text: str, language: str) -> str:
    if "STOP" in text:
        return text
    return text.rstrip() + "\n\n" + OPT_OUT.get(language, OPT_OUT["en"])


# ---------------------------------------------------------------- compliance preview

def outreach_check(db: Session, client: Client, biz: Business, channel: str) -> dict:
    """What may be prepared for this business on this channel (shown before drafting)."""
    messaging = Messaging(**client.messaging)
    try:
        display, _ = recipient_for(biz, channel)
    except OutreachBlocked as exc:
        return {"allowed": False, "permission_request_only": False, "recipient": None,
                "reasons": exc.reasons, "templates": {}}
    res = check_outreach(db, biz.lead, channel, display)
    templates = {lang.value: {k: bool(messaging.template(k, lang.value))
                              for k in ("sales_intro", "followup", "permission_request")}
                 for lang in Language}
    return {"allowed": res.allowed, "permission_request_only": res.permission_request_only,
            "recipient": display, "reasons": res.reasons, "templates": templates,
            "whatsapp_ready": bool(messaging.business_whatsapp_number and
                                   messaging.whatsapp_number_confirmed),
            "business_whatsapp_number": messaging.business_whatsapp_number}


# ---------------------------------------------------------------- drafting

def _facts(client: Client, biz: Business) -> dict:
    labels = {c.key: c.label for c in client_targeting(client).categories}
    return {"business_name": biz.name, "category": labels.get(biz.category, biz.category),
            "area": biz.area, "emirate": biz.emirate, "brands_they_mention": biz.brands or [],
            "products_they_mention": biz.product_categories or [],
            "their_description": biz.description}


def _ai_draft(db: Session, client: Client, biz: Business, messaging: Messaging, channel: str,
              language: str, purpose: str, ai_factory: Callable[[], OllamaClient],
              brand=None, brand_reason: str | None = None,
              others: list[dict] | None = None) -> tuple[str, str | None, str]:
    facts = _facts(client, biz)
    settings = load_system_settings(db)
    words = 80 if channel == Channel.WHATSAPP else 150
    system = (
        f"You write short, professional B2B {channel} messages on behalf of {client.name}. "
        f"Tone: {messaging.proposal_tone}\n"
        "Rules:\n"
        "- Use ONLY the facts given. ABOUT US describes the sender; ABOUT THE RECIPIENT "
        "describes the business you are writing to. Never mix them up.\n"
        "- Never mention prices, discounts, offers, percentages, stock availability or delivery "
        "times.\n"
        "- Never claim to be an authorised or official distributor, never claim to work with or "
        "supply specific brands, and never mention other customers or partners.\n"
        "- No boasting: do not call either company leading, largest, best, top or similar.\n"
        "- Do not invent people's names. Keep company names exactly as written.\n"
        "- Greet the business by its name (e.g. 'Hello <business name> team'). Never write "
        "placeholders such as [Name] or [Recipient's Name].\n"
        + ("- This is a follow-up: the recipient has NOT replied yet, so do not thank them for "
           "a reply.\n" if purpose == DraftPurpose.FOLLOWUP else "")
        + language_instruction(language))
    from .catalog import catalog_brands
    carried = catalog_brands(db, client.id, limit=8)
    task = (f"Write {PURPOSE_TEXT[DraftPurpose(purpose)]}. Maximum {words} words.\n"
            f"ABOUT US: {client.name}. Sender: {messaging.sender_name}. "
            f"{messaging.value_proposition} "
            + (f"Brands in our current catalogue: {', '.join(carried)} (you may say we supply "
               "products from these brands, nothing more). " if carried else "")
            + (f"Recommend {brand.name} products to this business first"
               + (f" ({brand_reason})" if brand_reason else "") + ". " if brand else "")
            + (f"You may add at most one short sentence saying we can also supply "
               f"{' and '.join(o['name'] for o in (others or [])[:2])}; do not describe them further. "
               if brand and others else "")
            + (f"You may include this exact sentence, unchanged: \"{brand.dealer_statement}\" "
               if brand and brand.authorized_dealer and brand.dealer_statement else
               (f"We are NOT an authorised or official {brand.name} dealer: never say or imply "
                "that. " if brand else ""))
            + (f"You may also include this approved wording, unchanged: \"{brand.approved_claims}\" "
               if brand and brand.approved_claims else "")
            + "\n"
            f"ABOUT THE RECIPIENT: {json.dumps(facts, ensure_ascii=False)}")
    with ai_factory() as ai:
        if channel == Channel.EMAIL:
            res = ai.chat(task + '\nReturn JSON: {"subject": "...", "body": "..."}', system=system,
                          model=settings.ollama_model, temperature=0.3, json_mode=True,
                          max_tokens=500)
            data = res.as_json()
            body, subject = str(data.get("body", "")).strip(), str(data.get("subject", "")).strip()
            if not body:
                raise AIError("AI returned an empty email")
            return body, subject or None, res.model
        res = ai.chat(task + "\nOutput only the message text.", system=system,
                      model=settings.ollama_model, temperature=0.3, max_tokens=350)
        return res.text.strip().strip('"'), None, res.model


def generate_draft(db: Session, client: Client, biz: Business, *, channel: str, language: str,
                   purpose: str, mode: str, username: str | None,
                   ai_factory: Callable[[], OllamaClient] = OllamaClient,
                   brand_key: str | None = None) -> OutreachDraft:
    lead = biz.lead
    messaging = Messaging(**client.messaging)
    from .brand_fit import brand_by_key, brand_fit
    brand, brand_reason, others = None, None, []
    if client.brands:
        fits = brand_fit(biz, client)
        if brand_key:
            brand = brand_by_key(client, brand_key)
            if brand is None:
                raise ValueError(f"Unknown brand '{brand_key}'")
            fit = next((f for f in fits if f["key"] == brand_key), None)
        else:
            fit = fits[0] if fits else None
            brand = brand_by_key(client, fit["key"]) if fit else None
        brand_reason = "; ".join(fit["reasons"]) if fit else None
        from .brand_fit import other_strong_fits
        others = other_strong_fits(fits, brand.key if brand else None) if brand else []
    display, _ = recipient_for(biz, channel)
    check = check_outreach(db, lead, channel, display, purpose)
    if not check.allowed:
        suggestion = "permission_request" if check.permission_request_only else None
        raise OutreachBlocked(check.reasons, suggestion)

    values = template_values(client, biz, messaging, brand, others, language)
    kind = PURPOSE_KIND.get(DraftPurpose(purpose), "sales_intro")
    warnings: list[str] = []
    subject = fill(EMAIL_SUBJECT[language], values) if channel == Channel.EMAIL else None
    generated_by = "template"
    body = None

    if mode == "ai":
        try:
            body, ai_subject, generated_by = _ai_draft(db, client, biz, messaging, channel,
                                                       language, purpose, ai_factory, brand,
                                                       brand_reason, others)
            subject = ai_subject or subject
            for wrong, right in SPELLING_FIXES.get(language, {}).items():
                body = body.replace(wrong, right)
            if client.name.lower() not in body.lower():
                warnings.append(f"The company name '{client.name}' is not written exactly as in "
                                "your profile (the AI may have translated or misspelled it).")
        except AIError as exc:
            warnings.append(f"Local AI unavailable ({exc}); used the template instead.")
            body = None
    if body is None:
        template = messaging.template(kind, language)
        if not template:
            raise ValueError(f"No {Language(language).name} template for '{kind}'. Add one in "
                             "Message Templates, or let the AI write the draft.")
        body = fill(template, values)
        generated_by = "template"

    body = re.sub(r"[ \t]{2,}", " ", body).replace(" .", ".")  # tidy empty placeholders
    body = ensure_opt_out(body, language)
    if channel == Channel.WHATSAPP and len(body) > MAX_WHATSAPP_CHARS:
        warnings.append(f"Message is {len(body)} characters; keep WhatsApp messages under "
                        f"{MAX_WHATSAPP_CHARS}.")
    facts_text = json.dumps(_facts(client, biz), ensure_ascii=False)
    if generated_by != "template":
        from .clients import client_brands
        own_names = " ".join(b.name.lower() for b in client_brands(client))
        own = {k.lower() for k in ScoringRules(**client.scoring_rules).brand_keywords
               if k.lower() in own_names}  # e.g. "examplefit" is part of our "Acme ExampleFit"
        approved = ([brand.dealer_statement] if brand and brand.authorized_dealer else []) + \
            ([brand.approved_claims] if brand and brand.approved_claims else [])
        warnings += check_draft(body + " " + (subject or ""), language, facts_text, purpose,
                                [k for k in ScoringRules(**client.scoring_rules).brand_keywords
                                 if k.lower() not in own], approved)
    # Every AI draft needs a person's approval before a chat can be opened.
    needs_review = generated_by != "template"
    if generated_by != "template" and language == "hi":
        warnings.append("Hindi AI drafts are often unreliable: a Hindi speaker should review it.")

    draft = OutreachDraft(
        lead_id=lead.id, channel=channel, language=language, purpose=purpose, subject=subject,
        body=body, generated_by=generated_by, status=DraftStatus.DRAFT, recipient=display,
        meta={"warnings": warnings, "needs_review": needs_review, "mode": mode,
              "brand": brand.key if brand else None, "brand_name": brand.name if brand else None,
              "brand_reason": brand_reason, "also_brands": [o["name"] for o in others],
              "permission_request_only": check.permission_request_only,
              "compliance_notes": check.reasons, "created_by": username})
    db.add(draft)
    if lead.status in (LeadStatus.NEW, LeadStatus.RESEARCHING, LeadStatus.VERIFIED,
                       LeadStatus.QUALIFIED):
        lead.status = LeadStatus.DRAFT_READY
    db.flush()
    agent_log(db, client.id, AgentName.PROPOSAL_WRITER, "draft",
              f"{ {'en': 'English', 'ar': 'Arabic', 'hi': 'Hindi'}[language]} "
              f"{ {'whatsapp': 'WhatsApp', 'email': 'email'}.get(channel, channel)} "
              f"{purpose.replace('_', ' ')} draft for "
              f"{biz.name} ({generated_by})" + (" - needs review" if needs_review else ""),
              LogLevel.WARNING if needs_review else LogLevel.INFO,
              {"draft_id": draft.id, "warnings": warnings}, business_id=biz.id)
    return draft


def edit_draft(draft: OutreachDraft, body: str, subject: str | None, username: str | None) -> None:
    if draft.status == DraftStatus.DISCARDED:
        raise ValueError("This draft was discarded")
    draft.body = body
    draft.subject = subject
    draft.approved_at = None
    draft.approved_by = None
    draft.status = DraftStatus.DRAFT
    meta = dict(draft.meta or {})
    meta["edited_by"] = username
    meta["edited_at"] = utcnow().isoformat(timespec="seconds")
    draft.meta = meta


def approve_draft(draft: OutreachDraft, username: str | None) -> None:
    if draft.status == DraftStatus.DISCARDED:
        raise ValueError("This draft was discarded")
    draft.status = DraftStatus.APPROVED
    draft.approved_at = utcnow()
    draft.approved_by = username


# ---------------------------------------------------------------- sending (manual)

def whatsapp_sent_today(db: Session, client_id: int) -> int:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(OutreachMessage).join(Lead).join(Business)
                     .where(Business.client_id == client_id,
                            OutreachMessage.channel == Channel.WHATSAPP,
                            OutreachMessage.created_at >= start,
                            OutreachMessage.status != MessageStatus.CANCELLED)) or 0


def prepare_message(db: Session, client: Client, draft: OutreachDraft,
                    username: str | None) -> OutreachMessage:
    lead = draft.lead
    biz = lead.business
    messaging = Messaging(**client.messaging)
    if draft.status == DraftStatus.DISCARDED:
        raise OutreachBlocked(["This draft was discarded."])
    if biz.is_demo:
        raise OutreachBlocked(["This is a DEMO business: chats and emails cannot be opened. "
                               "Drafts can still be written to show how it works."])
    if (draft.meta or {}).get("needs_review") and draft.status != DraftStatus.APPROVED:
        raise OutreachBlocked(["This AI draft needs review. Read it, edit if needed, then approve it."])
    display, _ = recipient_for(biz, draft.channel)
    check = check_outreach(db, lead, draft.channel, display, draft.purpose)
    if not check.allowed:
        raise OutreachBlocked(check.reasons)
    if draft.channel == Channel.WHATSAPP:
        if not messaging.business_whatsapp_number:
            raise OutreachBlocked(["Set the business WhatsApp number in Settings first."])
        if not messaging.whatsapp_number_confirmed:
            raise OutreachBlocked([
                "Confirm in Settings that the business WhatsApp number is registered and is the "
                "account logged in where chats will open (never a personal account)."])
        if whatsapp_sent_today(db, client.id) >= messaging.daily_whatsapp_limit:
            raise OutreachBlocked([f"Daily limit of {messaging.daily_whatsapp_limit} WhatsApp chats "
                                   "reached. This prevents bulk messaging."])
        if len(draft.body) > MAX_WHATSAPP_CHARS:
            raise OutreachBlocked([f"Message is longer than {MAX_WHATSAPP_CHARS} characters."])
        try:
            url = whatsapp_url(display, draft.body)
        except InvalidContact as exc:
            raise OutreachBlocked([str(exc)]) from exc
    elif draft.channel == Channel.EMAIL:
        url = mailto_url(display, draft.subject, draft.body)
    else:
        url = None
    now = utcnow()
    msg = OutreachMessage(lead_id=lead.id, draft_id=draft.id, channel=draft.channel,
                          recipient=display, body=draft.body, whatsapp_url=url,
                          status=MessageStatus.OPENED, opened_at=now, purpose=draft.purpose,
                          language=draft.language, created_by=username)
    db.add(msg)
    if draft.status != DraftStatus.APPROVED:
        approve_draft(draft, username)
    if lead.status in (LeadStatus.NEW, LeadStatus.RESEARCHING, LeadStatus.VERIFIED,
                       LeadStatus.QUALIFIED, LeadStatus.DRAFT_READY, LeadStatus.PERMISSION_PENDING):
        lead.status = LeadStatus.OPENED
    db.flush()
    agent_log(db, client.id, AgentName.WHATSAPP_OUTREACH, "prepared",
              f"Opened {draft.channel} chat with {biz.name} ({display}); waiting for manual send",
              details={"message_id": msg.id, "purpose": draft.purpose}, business_id=biz.id)
    return msg


def confirm_sent(db: Session, client: Client, msg: OutreachMessage, username: str | None) -> dict:
    if msg.status != MessageStatus.OPENED:
        raise ValueError(f"Message is {msg.status}; only opened messages can be confirmed")
    lead = msg.lead
    messaging = Messaging(**client.messaging)
    now = utcnow()
    msg.status = MessageStatus.SENT_CONFIRMED
    msg.sent_confirmed_at = now
    lead.last_contact_at = now
    if lead.status not in (LeadStatus.OPTED_OUT, LeadStatus.NOT_INTERESTED, LeadStatus.INTERESTED,
                           LeadStatus.REPLIED):
        lead.status = (LeadStatus.PERMISSION_PENDING if msg.purpose == DraftPurpose.PERMISSION_REQUEST
                       else LeadStatus.SENT)
    if msg.channel == Channel.WHATSAPP and msg.purpose == DraftPurpose.PERMISSION_REQUEST:
        db.add(ConsentRecord(business_id=lead.business_id, channel=Channel.WHATSAPP,
                             status=ConsentStatus.PENDING, basis="Permission request sent",
                             evidence=f"Message #{msg.id}", recorded_by=username))
    scheduled = None
    used = db.scalar(select(func.count()).select_from(Followup).where(
        Followup.lead_id == lead.id, Followup.status != FollowupStatus.CANCELLED)) or 0
    pending = db.scalar(select(func.count()).select_from(Followup).where(
        Followup.lead_id == lead.id, Followup.status == FollowupStatus.PENDING)) or 0
    if used < messaging.max_followups and not pending:
        due = now + timedelta(days=messaging.followup_interval_days)
        f = Followup(lead_id=lead.id, due_at=due,
                     note=f"No reply yet to the {msg.purpose.replace('_', ' ')} sent "
                          f"{now.date().isoformat()}")
        db.add(f)
        lead.next_followup_at = due
        scheduled = due.isoformat(timespec="minutes")
    db.flush()
    agent_log(db, client.id, AgentName.WHATSAPP_OUTREACH, "sent_confirmed",
              f"{username or 'User'} confirmed sending to {lead.business.name}"
              + (f"; follow-up scheduled for {scheduled[:10]}" if scheduled else ""),
              details={"message_id": msg.id}, business_id=lead.business_id)
    return {"status": msg.status, "lead_status": lead.status, "followup_scheduled": scheduled}


def cancel_message(db: Session, msg: OutreachMessage) -> None:
    if msg.status != MessageStatus.OPENED:
        raise ValueError("Only messages that were not sent can be cancelled")
    msg.status = MessageStatus.CANCELLED
    if msg.lead.status == LeadStatus.OPENED:
        msg.lead.status = LeadStatus.DRAFT_READY


REPLY_OUTCOMES = ("interested", "not_interested", "opted_out", "permission_granted", "replied")


def record_reply(db: Session, client: Client, msg: OutreachMessage, outcome: str,
                 summary: str | None, username: str | None) -> dict:
    if outcome not in REPLY_OUTCOMES:
        raise ValueError(f"outcome must be one of {REPLY_OUTCOMES}")
    if msg.status not in (MessageStatus.SENT_CONFIRMED, MessageStatus.REPLIED):
        raise ValueError("Record replies only for messages you have sent")
    lead = msg.lead
    biz = lead.business
    now = utcnow()
    msg.status = MessageStatus.REPLIED
    msg.replied_at = now
    msg.reply_summary = summary
    msg.interest_level = outcome
    lead.last_contact_at = now
    result = {"outcome": outcome}
    if outcome == "opted_out":
        result.update(opt_out_business(db, biz, summary or "Replied STOP / asked to stop", username))
    else:
        result["cancelled_followups"] = cancel_pending_followups(db, lead, "Lead replied")
        lead.next_followup_at = None
        if outcome == "interested":
            lead.status = LeadStatus.INTERESTED
        elif outcome == "not_interested":
            lead.status = LeadStatus.NOT_INTERESTED
        else:
            lead.status = LeadStatus.REPLIED
        if outcome == "permission_granted":
            db.add(ConsentRecord(business_id=biz.id, channel=msg.channel,
                                 status=ConsentStatus.GRANTED,
                                 basis=f"Replied yes to permission request on {now.date().isoformat()}",
                                 evidence=summary or f"Reply to message #{msg.id}",
                                 recorded_by=username))
    result["lead_status"] = lead.status
    db.flush()
    agent_log(db, client.id, AgentName.WHATSAPP_OUTREACH, "reply",
              f"{biz.name} replied: {outcome.replace('_', ' ')}", details={"message_id": msg.id},
              business_id=biz.id)
    return result


# ---------------------------------------------------------------- follow-up drafts

def draft_for_followup(db: Session, client: Client, followup: Followup, username: str | None,
                       ai_factory: Callable[[], OllamaClient] = OllamaClient) -> OutreachDraft:
    """Prepare the draft for a due follow-up: same channel and language as the last message
    sent, from the client's template, honouring consent (falls back to email or a
    permission request when WhatsApp marketing is not allowed)."""
    if followup.status != FollowupStatus.PENDING:
        raise OutreachBlocked([f"This follow-up is {followup.status}."])
    lead = followup.lead
    biz = lead.business
    messaging = Messaging(**client.messaging)
    last = db.scalar(select(OutreachMessage).where(
        OutreachMessage.lead_id == lead.id,
        OutreachMessage.status.in_([MessageStatus.SENT_CONFIRMED, MessageStatus.REPLIED]))
        .order_by(OutreachMessage.sent_confirmed_at.desc()).limit(1))
    language = last.language if last and last.language else messaging.default_language
    types = {c.contact_type for c in biz.contacts}
    channels = [last.channel] if last else []
    channels += [ch for ch in (Channel.WHATSAPP, Channel.EMAIL) if ch not in channels]
    reasons: list[str] = []
    for channel in channels:
        if channel not in types:
            continue
        display, _ = recipient_for(biz, channel)
        res = check_outreach(db, lead, channel, display, DraftPurpose.FOLLOWUP)
        purpose = DraftPurpose.FOLLOWUP
        if not res.allowed and res.permission_request_only:
            purpose = DraftPurpose.PERMISSION_REQUEST
        elif not res.allowed:
            reasons += res.reasons
            continue
        draft = generate_draft(db, client, biz, channel=channel, language=language,
                               purpose=purpose, mode="template", username=username,
                               ai_factory=ai_factory)
        followup.draft_id = draft.id
        agent_log(db, client.id, AgentName.FOLLOWUP_MANAGER, "followup_draft",
                  f"Prepared {channel} {purpose.replace('_', ' ')} draft for due follow-up with "
                  f"{biz.name}", details={"followup_id": followup.id, "draft_id": draft.id},
                  business_id=biz.id)
        return draft
    if not reasons:
        phone = next((format_phone_international(c.normalized_value) for c in biz.contacts
                      if c.contact_type == "phone"), None)
        reasons = [f"No WhatsApp or email contact to follow up on. Call {phone}, add a note, and "
                   "mark this follow-up done." if phone else
                   "No WhatsApp, email or phone contact to follow up on."]
    raise OutreachBlocked(reasons)
