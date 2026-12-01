"""Contact validation and normalization."""
import pytest

from app.services.csv_export import safe_cell
from app.services.normalize import (
    InvalidContact, format_phone_international, is_uae_mobile, normalize_business_name,
    normalize_email, normalize_phone, normalize_website,
)


@pytest.mark.parametrize("raw", [
    "+971 50 123 4567", "+971-50-1234567", "00971501234567", "0501234567", "050 123 4567",
    "501234567", "(050) 123-4567",
])
def test_uae_mobile_formats(raw):
    assert normalize_phone(raw) == "971501234567"


def test_uae_landline_and_tollfree():
    assert normalize_phone("04 222 3333") == "97142223333"
    assert normalize_phone("+971 2 444 5555") == "97124445555"
    assert normalize_phone("800 4444") == "9718004444"


def test_international_number():
    assert normalize_phone("+91 98765 43210") == "919876543210"


@pytest.mark.parametrize("raw", ["", "abc", "123", "+971 51 123 4567", "+971 50 123", "0000000000"])
def test_invalid_phones_rejected(raw):
    with pytest.raises(InvalidContact):
        normalize_phone(raw)


def test_mobile_detection_and_display():
    assert is_uae_mobile("971501234567")
    assert not is_uae_mobile("97142223333")
    assert format_phone_international("971501234567") == "+971 50 123 4567"
    assert format_phone_international("97142223333") == "+971 4 222 3333"


def test_email():
    assert normalize_email(" Sales@example.com ") == "sales@example.com"
    with pytest.raises(InvalidContact):
        normalize_email("not-an-email")


def test_website():
    assert normalize_website("www.example.com/") == ("https://www.example.com", "example.com")
    assert normalize_website("http://shop.example.com/about/")[1] == "shop.example.com"
    with pytest.raises(InvalidContact):
        normalize_website("not a site")


def test_business_name_normalization_for_duplicates():
    a = normalize_business_name("Al Noor Electronics Trading L.L.C.")
    b = normalize_business_name("AL NOOR ELECTRONICS")
    assert a == b == "al noor electronics"
    assert normalize_business_name("Star & Moon FZE") == "star and moon"


def test_csv_formula_injection_guard():
    assert safe_cell("=HYPERLINK(\"x\")").startswith("'")
    assert safe_cell("@SUM(A1)").startswith("'")
    assert safe_cell("+971 50 123 4567") == "+971 50 123 4567"
    assert safe_cell(["a", "b"]) == "a; b"
    assert safe_cell(None) == ""
