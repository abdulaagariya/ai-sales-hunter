"""Extract publicly published business details from a company website.

Collects only what the business itself publishes: name, general phone numbers,
published WhatsApp links, generic business emails (info@, sales@ ...), address,
description, and brand/product mentions. Emails that look personal (a person's name)
are NOT collected. Obfuscated/protected emails are not decoded.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from .clients import ScoringRules, Targeting
from .fetcher import FetchBlocked, FetchFailed, SafeFetcher
from .normalize import (
    InvalidContact, format_phone_international, normalize_email, normalize_phone,
    normalize_website,
)

MAX_EXTRA_PAGES = 4
GENERALIST_MIN_CATEGORIES = 5
_CONTACT_HINT = re.compile(
    r"contact|about|location|branch|store|showroom|reach|find-us|اتصل|تواصل|من-نحن", re.I)
_PHONE_TEXT = re.compile(
    r"(?:(?:\+|00)\s?971[\s.\-]?\(?0?\)?[\s.\-]?[1-9](?:[\s.\-]?\d){7,8})"
    r"|(?:(?<![\d+])0[2-9](?:[\s.\-]?\d){7,8}(?!\d))")
_EMAIL_TEXT = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}")
_EMAIL_JUNK = re.compile(
    r"\.(png|jpe?g|gif|svg|webp|css|js)$|@(example\.(com|org)|sentry|wixpress|domain\.com|"
    r"email\.com|yourdomain)", re.I)
GENERIC_EMAIL_LOCALS = {
    "info", "sales", "contact", "enquiry", "enquiries", "inquiry", "inquiries", "support",
    "hello", "office", "admin", "marketing", "orders", "order", "export", "import", "b2b",
    "wholesale", "trade", "procurement", "purchase", "purchasing", "business", "service",
    "customerservice", "customercare", "care", "help", "mail", "team", "general", "shop",
    "store", "partners", "partnerships", "dubai", "uae", "corporate", "accounts", "reservations",
    "booking", "bookings", "frontdesk", "reception",
}
_WA_PATTERNS = [
    re.compile(r"^https?://(?:www\.)?wa\.me/(\+?\d{8,15})", re.I),
    re.compile(r"^https?://(?:api|web)\.whatsapp\.com/send", re.I),
    re.compile(r"^whatsapp://send", re.I),
]
_LD_BUSINESS = re.compile(r"Organization|LocalBusiness|Store|Corporation|Hotel|Restaurant|"
                          r"MedicalClinic|BeautySalon|ShoppingCenter", re.I)


def is_generic_email(email: str) -> bool:
    local = email.split("@", 1)[0].lower()
    local = re.sub(r"[\d._\-+]+$", "", local)
    return local in GENERIC_EMAIL_LOCALS or any(local.startswith(g + sep) for g in
                                                 GENERIC_EMAIL_LOCALS for sep in (".", "_", "-"))


@dataclass
class FoundContact:
    contact_type: str
    value: str          # display value
    normalized: str
    source_url: str


@dataclass
class SiteReport:
    url: str
    website: str | None = None
    domain: str | None = None
    name: str | None = None
    description: str | None = None
    address: str | None = None
    area: str | None = None
    emirate: str | None = None
    contacts: list[FoundContact] = field(default_factory=list)
    brands: list[str] = field(default_factory=list)
    product_keywords: list[str] = field(default_factory=list)
    suggested_category: str | None = None
    category_evidence: list[str] = field(default_factory=list)
    pages_fetched: list[str] = field(default_factory=list)
    pages_skipped: list[dict] = field(default_factory=list)
    personal_emails_skipped: int = 0

    def as_dict(self) -> dict:
        d = self.__dict__.copy()
        d["contacts"] = [c.__dict__ for c in self.contacts]
        return d


# ---------------------------------------------------------------- page parsing

@dataclass
class PageFindings:
    names: list[str] = field(default_factory=list)
    description: str | None = None
    address: str | None = None
    phones: set[str] = field(default_factory=set)
    whatsapps: set[str] = field(default_factory=set)
    emails: set[str] = field(default_factory=set)
    text: str = ""
    title: str = ""
    contact_links: list[str] = field(default_factory=list)


def _ld_objects(soup: BeautifulSoup) -> list[dict]:
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop()
            if isinstance(obj, dict):
                if "@graph" in obj and isinstance(obj["@graph"], list):
                    stack.extend(obj["@graph"])
                out.append(obj)
            elif isinstance(obj, list):
                stack.extend(obj)
    return out


_ADDRESS_WORDS = re.compile(
    r"(road|rd|street|st|building|bldg|tower|shop|office|floor|flat|unit|p\.?\s?o\.?\s?box|"
    r"plot|block|warehouse|mall|centre|center|souq|dubai|sharjah|abu dhabi|ajman|uae|"
    r"united arab emirates)|شارع|مبنى|دبي", re.I)


def plausible_address(text: str | None) -> str | None:
    """Accept only short text that looks like a postal address (not marketing copy)."""
    if not text:
        return None
    text = " ".join(text.split())
    if len(text) > 160 or len(text) < 6:
        return None
    if not (re.search(r"\d", text) or _ADDRESS_WORDS.search(text)):
        return None
    return text


def _format_address(addr) -> str | None:
    if isinstance(addr, str):
        return addr.strip()[:300] or None
    if isinstance(addr, dict):
        parts = [addr.get(k) for k in ("streetAddress", "addressLocality", "addressRegion",
                                         "addressCountry")]
        text = ", ".join(str(p).strip() for p in parts if p and isinstance(p, str))
        return text[:300] or None
    return None


def parse_page(html: str, page_url: str) -> PageFindings:
    soup = BeautifulSoup(html, "html.parser")
    f = PageFindings()

    for obj in _ld_objects(soup):
        types = obj.get("@type", "")
        types = " ".join(types) if isinstance(types, list) else str(types)
        if not _LD_BUSINESS.search(types):
            continue
        if isinstance(obj.get("name"), str):
            f.names.append(obj["name"].strip())
        if not f.address and obj.get("address"):
            f.address = plausible_address(_format_address(obj["address"]))
        for key in ("telephone", "faxNumber"):
            if key == "telephone" and isinstance(obj.get(key), str):
                f.phones.add(obj[key])
        if isinstance(obj.get("email"), str):
            f.emails.add(obj["email"].replace("mailto:", ""))
        if not f.description and isinstance(obj.get("description"), str):
            f.description = obj["description"].strip()[:500]

    og = soup.find("meta", property="og:site_name")
    if og and og.get("content"):
        f.names.append(og["content"].strip())
    if soup.title and soup.title.string:
        f.title = soup.title.string.strip()
        title = re.split(r"\s[|\-–—:]\s", soup.title.string.strip())[0].strip()
        if title:
            f.names.append(title)
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if not f.description and meta_desc and meta_desc.get("content"):
        f.description = meta_desc["content"].strip()[:500]
    if not f.address:
        addr_tag = soup.find("address")
        if addr_tag:
            f.address = plausible_address(addr_tag.get_text(" "))

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("tel:"):
            f.phones.add(href[4:])
        elif low.startswith("mailto:"):
            f.emails.add(href[7:].split("?")[0])
        elif any(p.match(href) for p in _WA_PATTERNS):
            m = _WA_PATTERNS[0].match(href)
            if m:
                f.whatsapps.add(m.group(1))
            else:
                phone = parse_qs(urlsplit(href).query).get("phone", [""])[0]
                if phone:
                    f.whatsapps.add(phone)
        elif not re.match(r"^[a-z]+:", low) or low.startswith(("http://", "https://")):
            absolute = urljoin(page_url, href).split("#")[0]
            if _CONTACT_HINT.search(a.get_text(" ") or "") or                     _CONTACT_HINT.search(urlsplit(absolute).path):
                f.contact_links.append(absolute)

    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    f.text = " ".join(soup.get_text(" ").split())
    f.phones.update(m.group(0) for m in _PHONE_TEXT.finditer(f.text))
    f.emails.update(m.group(0) for m in _EMAIL_TEXT.finditer(f.text))
    return f


# ---------------------------------------------------------------- keyword intelligence

def _word(phrase: str) -> str:
    """Whole-word pattern that also accepts simple plurals (laptop -> laptops)."""
    return r"(?<![\w])" + re.escape(phrase.lower()) + r"(?:s|es)?(?![\w])"


def _contains(text: str, phrase: str) -> bool:
    return re.search(_word(phrase), text) is not None


def match_keywords(text: str, keywords: list[str]) -> list[str]:
    low = text.lower()
    return [k for k in keywords if k.strip() and _contains(low, k.strip())]


def _count(text: str, phrase: str) -> int:
    return len(re.findall(_word(phrase), text))


def suggest_category(text: str, targeting: Targeting, strong_text: str = ""
                     ) -> tuple[str | None, list[str]]:
    """Score categories by keyword mentions. Name/titles/descriptions/URLs ("strong text")
    weigh 3x more than body text; body mentions are capped per keyword so one long
    product list cannot dominate."""
    body, strong = text.lower(), strong_text.lower()
    best, best_score, best_hits = None, 0.0, []
    covered = 0
    for cat in targeting.categories:
        score, hits = 0.0, []
        for kw in (k.strip() for k in cat.keywords if k.strip()):
            n_body, n_strong = min(_count(body, kw), 5), _count(strong, kw)
            if n_body or n_strong:
                hits.append(kw)
                score += 1 + 0.2 * n_body + 3 * n_strong
        if hits:
            covered += 1
        if score > best_score:
            best, best_score, best_hits = cat.key, score, hits
    general = targeting.general_category
    if general and covered >= GENERALIST_MIN_CATEGORIES and best != general:
        return general, [f"covers {covered} of the target categories"] + best_hits[:3]
    return best, best_hits


def guess_location(texts: list[str], targeting: Targeting) -> tuple[str | None, str | None]:
    """Find the most specific configured location mentioned (address first, then page text)."""
    locs = sorted(targeting.locations, key=lambda l: (l.name == l.emirate, -len(l.name)))
    for text in texts:
        if not text:
            continue
        for loc in locs:
            if _contains(text.lower(), loc.name):
                return loc.name, loc.emirate
    return None, None


# ---------------------------------------------------------------- site analysis

def _same_site(a: str, b: str) -> bool:
    ha, hb = (urlsplit(a).hostname or "").lower(), (urlsplit(b).hostname or "").lower()
    strip = lambda h: h[4:] if h.startswith("www.") else h  # noqa: E731
    return strip(ha) == strip(hb)


def analyze_website(fetcher: SafeFetcher, url: str, targeting: Targeting,
                    scoring: ScoringRules) -> SiteReport:
    try:
        website, domain = normalize_website(url)
    except InvalidContact as exc:
        raise FetchBlocked(str(exc)) from exc
    report = SiteReport(url=url, website=website, domain=domain)

    first = fetcher.fetch(website)  # errors propagate: nothing to analyse
    pages = [(first.url, parse_page(first.text, first.url))]
    report.pages_fetched.append(first.url)

    candidates, seen = [], {first.url.rstrip("/")}
    for link in pages[0][1].contact_links:
        clean = link.rstrip("/")
        if clean and clean not in seen and _same_site(clean, first.url):
            candidates.append(clean)
            seen.add(clean)
    for link in candidates[:MAX_EXTRA_PAGES]:
        try:
            res = fetcher.fetch(link)
            pages.append((res.url, parse_page(res.text, res.url)))
            report.pages_fetched.append(res.url)
        except (FetchBlocked, FetchFailed) as exc:
            report.pages_skipped.append({"url": link, "reason": str(exc)})

    # Merge findings, remembering where each contact was found.
    seen_contacts: set[tuple[str, str]] = set()

    def add(ctype: str, raw: str, page_url: str) -> None:
        try:
            if ctype == "email":
                norm = normalize_email(raw)
                display = norm
            else:
                norm = normalize_phone(raw)
                display = format_phone_international(norm)
        except InvalidContact:
            return
        if (ctype, norm) in seen_contacts:
            return
        seen_contacts.add((ctype, norm))
        report.contacts.append(FoundContact(ctype, display, norm, page_url))

    all_text = []
    for page_url, f in pages:
        report.name = report.name or next((n for n in f.names if 2 <= len(n) <= 120), None)
        report.description = report.description or f.description
        report.address = report.address or f.address
        for raw in sorted(f.whatsapps):
            add("whatsapp", raw, page_url)
        for raw in sorted(f.phones):
            add("phone", raw, page_url)
        for raw in sorted(f.emails):
            if _EMAIL_JUNK.search(raw):
                continue
            if is_generic_email(raw):
                add("email", raw, page_url)
            else:
                report.personal_emails_skipped += 1
        all_text.append(f.text)

    corpus = " ".join([report.name or "", report.description or ""] + all_text)
    strong = " ".join([report.name or "", report.description or ""] +
                      [f.title for _, f in pages] +
                      [urlsplit(u).path.replace("-", " ").replace("/", " ") for u, _ in pages])
    report.brands = match_keywords(corpus, scoring.brand_keywords)
    report.product_keywords = match_keywords(corpus, scoring.product_keywords)
    report.suggested_category, report.category_evidence = suggest_category(
        corpus, targeting, strong)
    report.area, report.emirate = guess_location([report.address or "", corpus], targeting)
    return report
