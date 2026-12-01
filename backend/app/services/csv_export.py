"""CSV writing with spreadsheet formula-injection protection."""
from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
# Phone numbers / plain numbers like "+971 50 123 4567" or "-12.5" are not formulas.
_PLAIN_NUMBER = re.compile(r"^[+-][\d\s().-]+$")


def safe_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(v) for v in value)
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES) and not _PLAIN_NUMBER.match(text):
        return "'" + text
    return text


def to_csv(headers: list[str], rows: Iterable[list]) -> str:
    buf = io.StringIO()
    # UTF-8 BOM so Excel shows Arabic text correctly.
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow(headers)
    for row in rows:
        w.writerow([safe_cell(v) for v in row])
    return buf.getvalue()
