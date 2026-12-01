"""OpenStreetMap discovery via the public Overpass API.

OpenStreetMap data is open (ODbL). Attribution required: "© OpenStreetMap contributors".
Only the search (tag filters + map box) is sent to Overpass; no customer data.
Fair use: one query at a time, small areas, a result limit and an honest User-Agent.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

import httpx

from .clients import TargetCategory, TargetLocation
from .fetcher import USER_AGENT

DEFAULT_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
MAX_RESULTS = 500
_query_lock = threading.Lock()  # one Overpass query at a time (fair use)

_FILTER_PART = re.compile(r"^([a-z_:]{1,30})=([A-Za-z0-9_:;-]{1,40})$")


class OverpassError(Exception):
    pass


def parse_filter(f: str) -> list[tuple[str, str]]:
    parts = []
    for piece in f.split("+"):
        m = _FILTER_PART.match(piece)
        if not m:
            raise ValueError(f"Invalid OpenStreetMap filter: {f}")
        parts.append((m.group(1), m.group(2)))
    return parts


def build_query(filters: list[str], bbox: list[float], limit: int = 200, timeout: int = 60) -> str:
    if not filters:
        raise ValueError("No OpenStreetMap filters configured for the chosen categories")
    s, w, n, e = bbox
    box = f"({s},{w},{n},{e})"
    lines = []
    for f in sorted(set(filters)):
        tags = "".join(f'["{k}"="{v}"]' for k, v in parse_filter(f))
        lines.append(f"  nwr{tags}{box};")
    limit = max(1, min(int(limit), MAX_RESULTS))
    return (f"[out:json][timeout:{timeout}];\n(\n" + "\n".join(lines) +
            f"\n);\nout center tags {limit};")


def element_matches(tags: dict, f: str) -> bool:
    return all(tags.get(k) == v for k, v in parse_filter(f))


def classify(tags: dict, categories: list[TargetCategory]) -> str | None:
    for cat in categories:
        if any(element_matches(tags, f) for f in cat.osm_filters):
            return cat.key
    return None


def _first(tags: dict, *keys: str) -> str | None:
    for k in keys:
        v = tags.get(k)
        if v and v.strip():
            return v.strip()
    return None


def _split_multi(value: str | None) -> list[str]:
    return [p.strip() for p in re.split(r"[;,]", value or "") if p.strip()]


@dataclass
class OsmCandidate:
    osm_type: str
    osm_id: int
    name: str
    category: str
    website: str | None
    phones: list[str] = field(default_factory=list)
    whatsapps: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    address: str | None = None
    area: str | None = None
    emirate: str | None = None
    brands: list[str] = field(default_factory=list)
    lat: float | None = None
    lon: float | None = None

    @property
    def source_url(self) -> str:
        return f"https://www.openstreetmap.org/{self.osm_type}/{self.osm_id}"


def to_candidate(el: dict, categories: list[TargetCategory], location: TargetLocation
                 ) -> OsmCandidate | None:
    tags = el.get("tags") or {}
    name = _first(tags, "name:en", "name", "brand", "operator")
    category = classify(tags, categories)
    if not name or not category:
        return None
    street = " ".join(p for p in [tags.get("addr:housenumber"), tags.get("addr:street")] if p)
    addr_parts = [street, tags.get("addr:suburb"), tags.get("addr:city")]
    center = el.get("center") or {}
    return OsmCandidate(
        osm_type=el.get("type", "node"), osm_id=int(el.get("id", 0)), name=name[:200],
        category=category,
        website=_first(tags, "website", "contact:website", "url"),
        phones=_split_multi(_first(tags, "phone", "contact:phone", "contact:mobile")),
        whatsapps=_split_multi(_first(tags, "contact:whatsapp", "whatsapp")),
        emails=_split_multi(_first(tags, "email", "contact:email")),
        address=", ".join(p for p in addr_parts if p) or None,
        area=tags.get("addr:suburb") or location.name,
        emirate=location.emirate,
        brands=_split_multi(tags.get("brand")),
        lat=el.get("lat", center.get("lat")), lon=el.get("lon", center.get("lon")),
    )


class OverpassClient:
    def __init__(self, url: str = DEFAULT_OVERPASS_URL,
                 transport: httpx.BaseTransport | None = None, timeout: float = 90.0):
        self.url = url
        self._http = httpx.Client(transport=transport, timeout=timeout,
                                  headers={"User-Agent": USER_AGENT})

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def run(self, query: str) -> list[dict]:
        with _query_lock:
            try:
                r = self._http.post(self.url, data={"data": query})
            except httpx.HTTPError as exc:
                raise OverpassError(f"OpenStreetMap service unreachable: {exc}") from exc
        if r.status_code == 429:
            raise OverpassError("OpenStreetMap service is busy (rate limited). Try again later.")
        if r.status_code == 504:
            raise OverpassError("OpenStreetMap service timed out. Try a smaller area.")
        if r.status_code >= 400:
            raise OverpassError(f"OpenStreetMap service error {r.status_code}")
        try:
            return r.json().get("elements", [])
        except ValueError as exc:
            raise OverpassError("Unexpected response from OpenStreetMap service") from exc
