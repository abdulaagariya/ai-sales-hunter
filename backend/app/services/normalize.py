"""Normalization and validation of contact data (phones, emails, websites, names)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from email_validator import EmailNotValidError, validate_email

UAE_CC = "971"
# UAE mobile prefixes after country code: 50, 52, 54, 55, 56, 58
_UAE_MOBILE = re.compile(r"^9715[024568]\d{7}$")
# UAE landline: area codes 2,3,4,6,7,9 + 7 digits
_UAE_LANDLINE = re.compile(r"^971[234679]\d{7}$")
# UAE toll-free / shared-cost numbers are valid for calls but not WhatsApp.
_UAE_SPECIAL = re.compile(r"^971(800|600)\d{4,7}$")


class InvalidContact(ValueError):
    pass


def normalize_phone(raw: str, default_cc: str = UAE_CC) -> str:
    """Return a phone number as E.164 digits without '+', e.g. '971501234567'.

    Accepts '+971 50 123 4567', '00971501234567', '050-123-4567', '04 123 4567'.
    Raises InvalidContact if the result is not a plausible number.
    """
    if raw is None:
        raise InvalidContact("phone is empty")
    text = str(raw).strip()
    if not text:
        raise InvalidContact("phone is empty")
    if re.search(r"[A-Za-z]", text.replace("ext", "")):
        raise InvalidContact(f"phone contains letters: {raw!r}")
    has_plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    if has_plus:
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = default_cc + digits[1:]
    elif default_cc == UAE_CC and re.fullmatch(r"5[024568]\d{7}|(800|600)\d{4,7}", digits):
        digits = UAE_CC + digits

    if digits.startswith(UAE_CC):
        if _UAE_MOBILE.match(digits) or _UAE_LANDLINE.match(digits) or _UAE_SPECIAL.match(digits):
            return digits
        raise InvalidContact(f"not a valid UAE number: {raw!r}")
    if 8 <= len(digits) <= 15 and not digits.startswith("0"):
        return digits
    raise InvalidContact(f"not a valid international number: {raw!r}")


def is_uae_mobile(e164_digits: str) -> bool:
    return bool(_UAE_MOBILE.match(e164_digits))


def format_phone_international(e164_digits: str) -> str:
    """'971501234567' -> '+971 50 123 4567' (UAE), generic '+<digits>' otherwise."""
    d = e164_digits
    if _UAE_MOBILE.match(d):
        return f"+971 {d[3:5]} {d[5:8]} {d[8:]}"
    if _UAE_LANDLINE.match(d):
        return f"+971 {d[3]} {d[4:7]} {d[7:]}"
    return f"+{d}"


def normalize_email(raw: str) -> str:
    try:
        result = validate_email(str(raw).strip(), check_deliverability=False)
    except EmailNotValidError as exc:
        raise InvalidContact(f"invalid email: {raw!r}") from exc
    return result.normalized.lower()


def normalize_website(raw: str) -> tuple[str, str]:
    """Return (clean_url, domain). Domain drops 'www.' for duplicate detection."""
    text = str(raw).strip()
    if not text:
        raise InvalidContact("website is empty")
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if not host or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise InvalidContact(f"invalid website: {raw!r}")
    domain = host[4:] if host.startswith("www.") else host
    path = parts.path.rstrip("/")
    return f"{parts.scheme.lower()}://{host}{path}", domain


_LEGAL_SUFFIXES = re.compile(
    r"\b(l\.?l\.?c|fzco|fze|fzc|fz[- ]llc|est|establishment|trading|co|company|ltd|"
    r"limited|group|l\.?t\.?d|dmcc|inc|corp|corporation)\b\.?",
    re.I,
)


def normalize_business_name(name: str) -> str:
    """Lower-case name without legal suffixes or punctuation, for duplicate detection."""
    text = name.lower().replace("&", " and ")
    text = _LEGAL_SUFFIXES.sub(" ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_contact(contact_type: str, value: str) -> str:
    if contact_type in ("phone", "whatsapp"):
        return normalize_phone(value)
    if contact_type == "email":
        return normalize_email(value)
    raise InvalidContact(f"unknown contact type {contact_type!r}")
