"""Business Hunter: save discovered businesses (with duplicate handling), CSV import,
and background OpenStreetMap hunts."""
from __future__ import annotations

import csv
import io
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal, utcnow
from ..enums import AgentName, LogLevel, SourceType, UAE_EMIRATES
from ..models import Business, Client, ResearchSource
from ..schemas import BusinessCreate, ContactIn
from . import businesses as biz_svc
from . import osm
from .clients import Targeting, client_targeting
from .logs import agent_log
from .normalize import InvalidContact, normalize_contact
from .website_intel import SiteReport, is_generic_email

ON_DUPLICATE = ("skip", "merge")


# ---------------------------------------------------------------- saving

@dataclass
class SaveOutcome:
    status: str                     # created | merged | duplicate | error
    business_id: int | None = None
    name: str | None = None
    message: str | None = None
    contacts_added: int = 0
    warnings: list[str] = field(default_factory=list)


def _valid_contacts(raw: list[tuple[str, str, str | None]], warnings: list[str]) -> list[ContactIn]:
    out, seen = [], set()
    for ctype, value, source_url in raw:
        try:
            norm = normalize_contact(ctype, value)
        except InvalidContact:
            warnings.append(f"Skipped invalid {ctype}: {value!r}")
            continue
        if (ctype, norm) in seen:
            continue
        seen.add((ctype, norm))
        out.append(ContactIn(contact_type=ctype, value=value, source_url=source_url))
    return out


def merge_into(db: Session, existing: Business, data: BusinessCreate,
               verified_at: datetime | None = None) -> int:
    """Add new contacts and fill empty fields on an existing business. Returns contacts added."""
    added = 0
    for c in data.contacts:
        try:
            contact = biz_svc.add_contact(db, existing, c)
            if verified_at:
                contact.verified_at = verified_at
            added += 1
        except ValueError:
            continue
    for f in ("address", "area", "emirate", "description", "source_url"):
        if not getattr(existing, f) and getattr(data, f):
            setattr(existing, f, getattr(data, f))
    if not existing.website and data.website:
        try:
            biz_svc.set_website(existing, data.website)
        except ValueError:
            pass
    for f in ("brands", "product_categories"):
        new = getattr(data, f) or []
        if new:
            current = list(getattr(existing, f) or [])
            lower = {x.lower() for x in current}
            setattr(existing, f, current + [x for x in new if x.lower() not in lower])
    return added


def save_business(db: Session, client: Client, data: BusinessCreate, on_duplicate: str = "skip",
                  verified_at: datetime | None = None) -> SaveOutcome:
    """Create a business, or skip/merge when it already exists for this client."""
    try:
        with db.begin_nested():
            biz = biz_svc.create_business(db, client, data)
            if verified_at:
                for c in biz.contacts:
                    c.verified_at = verified_at
        return SaveOutcome("created", biz.id, biz.name, contacts_added=len(biz.contacts))
    except biz_svc.DuplicateBusiness as dup:
        if on_duplicate == "merge":
            with db.begin_nested():
                existing = biz_svc_reload(db, dup.existing.id)
                n = merge_into(db, existing, data, verified_at)
            return SaveOutcome("merged", existing.id, existing.name,
                               f"Merged into existing record ({dup.reason})", contacts_added=n)
        return SaveOutcome("duplicate", dup.existing.id, dup.existing.name,
                           f"Already exists: {dup.reason}")
    except ValueError as exc:
        return SaveOutcome("error", name=data.name, message=str(exc))


def biz_svc_reload(db: Session, business_id: int) -> Business:
    return db.scalar(select(Business).where(Business.id == business_id)
                     .execution_options(populate_existing=True))


def get_or_create_source(db: Session, client: Client, source_type: str, name: str,
                         url: str | None = None, terms_notes: str | None = None) -> ResearchSource:
    src = db.scalar(select(ResearchSource).where(
        ResearchSource.client_id == client.id, ResearchSource.source_type == source_type,
        ResearchSource.name == name))
    if not src:
        src = ResearchSource(client_id=client.id, source_type=source_type, name=name, url=url,
                             terms_notes=terms_notes)
        db.add(src)
        db.flush()
    return src


# ---------------------------------------------------------------- website → business

def report_to_business(report: SiteReport, category: str, name: str | None = None
                       ) -> BusinessCreate:
    return BusinessCreate(
        name=(name or report.name or report.domain or "Unknown")[:200],
        category=category, website=report.website, address=report.address,
        area=report.area, emirate=report.emirate, description=report.description,
        brands=report.brands or None, product_categories=report.product_keywords or None,
        source_url=report.pages_fetched[0] if report.pages_fetched else report.url,
        contacts=[ContactIn(contact_type=c.contact_type, value=c.value, source_url=c.source_url)
                  for c in report.contacts][:20],
    )


# ---------------------------------------------------------------- CSV import

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 5000
HEADER_ALIASES = {
    "name": ["name", "business_name", "business name", "company", "company_name",
             "company name", "business", "shop_name", "shop name"],
    "category": ["category", "business_category", "business category", "type"],
    "website": ["website", "url", "web", "site", "web_site"],
    "phone": ["phone", "telephone", "tel", "landline", "phone_number", "phone number",
              "mobile", "contact_number", "contact number"],
    "whatsapp": ["whatsapp", "whatsapp_number", "whatsapp number", "wa"],
    "email": ["email", "e-mail", "email_address", "email address", "mail"],
    "address": ["address", "full_address", "full address"],
    "area": ["area", "district", "neighbourhood", "neighborhood", "community", "location"],
    "emirate": ["emirate", "city", "state"],
    "source_url": ["source_url", "source url", "source", "source_link", "listing_url"],
    "brands": ["brands", "brand"],
    "product_categories": ["product_categories", "product categories", "products"],
    "notes": ["notes", "note", "comments", "comment"],
}
CSV_TEMPLATE_HEADERS = ["name", "category", "website", "phone", "whatsapp", "email", "address",
                        "area", "emirate", "source_url", "brands", "product_categories", "notes"]


class CsvError(ValueError):
    pass


def decode_csv(raw: bytes) -> tuple[str, list[str]]:
    if len(raw) > MAX_CSV_BYTES:
        raise CsvError("File is larger than 5 MB")
    if b"\x00" in raw[:4096]:
        raise CsvError("This does not look like a CSV text file")
    try:
        return raw.decode("utf-8-sig"), []
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), [
            "File is not UTF-8; read as Windows-1252. Save as 'CSV UTF-8' to keep Arabic text."]


def _map_headers(headers: list[str]) -> dict[str, str]:
    mapping = {}
    for h in headers:
        key = (h or "").strip().lower()
        for field_name, aliases in HEADER_ALIASES.items():
            if key in aliases and field_name not in mapping.values():
                mapping[h] = field_name
                break
    return mapping


def _split(value: str | None) -> list[str]:
    import re
    return [p.strip() for p in re.split(r"[;|\n]", value or "") if p.strip()]


@dataclass
class CsvRow:
    row: int
    data: BusinessCreate | None
    status: str = "new"       # new | duplicate | error
    messages: list[str] = field(default_factory=list)
    duplicate_of: int | None = None
    name: str | None = None

    def as_dict(self) -> dict:
        return {"row": self.row, "name": self.name, "status": self.status,
                "messages": self.messages, "duplicate_of": self.duplicate_of,
                "category": self.data.category if self.data else None,
                "contacts": len(self.data.contacts) if self.data else 0}


def parse_csv(db: Session, client: Client, raw: bytes) -> tuple[list[CsvRow], list[str]]:
    text, notes = decode_csv(raw)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise CsvError("The CSV file has no header row")
    mapping = _map_headers(reader.fieldnames)
    if "name" not in mapping.values():
        raise CsvError("A 'name' (or 'business_name' / 'company') column is required. "
                       f"Found columns: {', '.join(reader.fieldnames)}")
    unknown = [h for h in reader.fieldnames if h not in mapping and h]
    if unknown:
        notes.append(f"Ignored columns: {', '.join(unknown)}")

    targeting: Targeting = client_targeting(client)
    cat_lookup = {c.key.lower(): c.key for c in targeting.categories}
    cat_lookup.update({c.label.lower(): c.key for c in targeting.categories})
    loc_lookup = {l.name.lower(): l for l in targeting.locations}
    fallback_cat = "other" if "other" in cat_lookup.values() else None

    rows: list[CsvRow] = []
    batch_keys: dict[str, int] = {}
    for i, raw_row in enumerate(reader, start=2):
        if i - 1 > MAX_CSV_ROWS:
            notes.append(f"Only the first {MAX_CSV_ROWS} rows were read")
            break
        r = {mapping[k]: (v or "").strip() for k, v in raw_row.items() if k in mapping}
        if not any(r.values()):
            continue
        msgs: list[str] = []
        name = r.get("name", "")
        row = CsvRow(row=i, data=None, name=name or None)
        if len(name) < 2:
            row.status, row.messages = "error", ["Missing business name"]
            rows.append(row)
            continue

        cat_raw = r.get("category", "").lower()
        category = cat_lookup.get(cat_raw) or fallback_cat
        if cat_raw and cat_raw not in cat_lookup:
            msgs.append(f"Unknown category '{r['category']}'" +
                        (" → set to 'other'" if category else ""))
        if not category:
            row.status, row.messages = "error", msgs + ["No valid category"]
            rows.append(row)
            continue

        emirate = None
        em_raw = r.get("emirate", "")
        if em_raw:
            emirate = next((e for e in UAE_EMIRATES if e.lower() == em_raw.lower()), None)
            if not emirate and em_raw.lower() in loc_lookup:
                emirate = loc_lookup[em_raw.lower()].emirate
                r.setdefault("area", em_raw)
            if not emirate:
                msgs.append(f"Unknown emirate '{em_raw}' ignored")
        area = r.get("area") or None
        if area and not emirate and area.lower() in loc_lookup:
            emirate = loc_lookup[area.lower()].emirate

        raw_contacts = ([("phone", p, None) for p in _split(r.get("phone"))] +
                        [("whatsapp", p, None) for p in _split(r.get("whatsapp"))] +
                        [("email", e, None) for e in _split(r.get("email"))])
        contacts = _valid_contacts(raw_contacts, msgs)
        for c in contacts:
            if c.contact_type == "email" and not is_generic_email(c.value):
                msgs.append(f"'{c.value}' looks like a personal email; make sure you may use it")
        try:
            data = BusinessCreate(
                name=name[:200], category=category, website=r.get("website") or None,
                address=r.get("address") or None, area=area, emirate=emirate,
                source_url=r.get("source_url") or None, notes=r.get("notes") or None,
                brands=_split(r.get("brands")) or None,
                product_categories=_split(r.get("product_categories")) or None,
                contacts=contacts[:20])
        except ValidationError as exc:
            row.status = "error"
            row.messages = msgs + [f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                   for e in exc.errors()]
            rows.append(row)
            continue
        row.data = data
        row.messages = msgs

        key = biz_svc.normalize_business_name(name) + "|" + (emirate or "")
        if key in batch_keys:
            row.status, row.duplicate_of = "duplicate", None
            row.messages.append(f"Same business as row {batch_keys[key]} in this file")
        else:
            batch_keys[key] = i
            dup = biz_svc.find_duplicate(db, client.id, data.name, data.website, data.emirate,
                                         [(c.contact_type, normalize_contact(c.contact_type, c.value))
                                          for c in data.contacts])
            if dup:
                row.status, row.duplicate_of = "duplicate", dup[0].id
                row.messages.append(f"Already in CRM as '{dup[0].name}' ({dup[1]})")
        rows.append(row)
    return rows, notes


def import_csv(db: Session, client: Client, raw: bytes, filename: str, on_duplicate: str,
               username: str | None) -> dict:
    rows, notes = parse_csv(db, client, raw)
    source = get_or_create_source(db, client, SourceType.CSV_IMPORT, f"CSV: {filename}"[:200])
    counts = {"created": 0, "merged": 0, "duplicate": 0, "error": 0}
    results = []
    for row in rows:
        if row.status == "error" or row.data is None:
            counts["error"] += 1
            results.append(row.as_dict())
            continue
        if row.status == "duplicate" and row.duplicate_of is None:  # duplicate within file
            counts["duplicate"] += 1
            results.append(row.as_dict())
            continue
        row.data.source_id = source.id
        out = save_business(db, client, row.data, on_duplicate)
        counts[out.status] += 1
        d = row.as_dict()
        d.update(status=out.status, business_id=out.business_id,
                 messages=row.messages + ([out.message] if out.message else []))
        results.append(d)
    source.last_run_at = utcnow()
    source.records_found += counts["created"]
    agent_log(db, client.id, AgentName.BUSINESS_HUNTER, "csv_import",
              f"CSV '{filename}': {counts['created']} new, {counts['merged']} merged, "
              f"{counts['duplicate']} duplicates, {counts['error']} errors",
              details={"filename": filename, **counts, "by": username})
    db.commit()
    return {"counts": counts, "notes": notes, "rows": results[:500], "source_id": source.id}


def csv_template() -> str:
    example = ["Example Electronics Trading LLC", "electronics_wholesaler",
               "https://example.com", "04 123 4567", "+971 50 123 4567", "sales@example.com",
               "Shop 12, Naif Road", "Deira", "Dubai", "https://example.com/contact",
               "Samsung; Sony", "Smartphones; Accessories", ""]
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow(CSV_TEMPLATE_HEADERS)
    w.writerow(example)
    return buf.getvalue()


# ---------------------------------------------------------------- background jobs

@dataclass
class Job:
    id: str
    kind: str
    client_id: int
    params: dict
    status: str = "queued"          # queued | running | done | failed
    progress: str = ""
    result: dict | None = None
    error: str | None = None
    started_at: str = field(default_factory=lambda: utcnow().isoformat(timespec="seconds"))
    finished_at: str | None = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


class JobManager:
    def __init__(self, keep: int = 50):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._keep = keep

    def start(self, kind: str, client_id: int, params: dict, target) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], kind=kind, client_id=client_id, params=params)
        with self._lock:
            running = [j for j in self._jobs.values()
                       if j.kind == kind and j.status in ("queued", "running")]
            if running:
                raise RuntimeError("A hunt is already running. Wait for it to finish.")
            self._jobs[job.id] = job
            for old in sorted(self._jobs.values(), key=lambda j: j.started_at)[:-self._keep]:
                self._jobs.pop(old.id, None)
        threading.Thread(target=self._run, args=(job, target), daemon=True).start()
        return job

    @staticmethod
    def _run(job: Job, target) -> None:
        job.status = "running"
        try:
            job.result = target(job)
            job.status = "done"
        except Exception as exc:  # reported to UI and logged by target
            job.error = str(exc)
            job.status = "failed"
        finally:
            job.finished_at = utcnow().isoformat(timespec="seconds")

    def get(self, job_id: str, client_id: int) -> Job | None:
        job = self._jobs.get(job_id)
        return job if job and job.client_id == client_id else None

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()

    def list(self, client_id: int) -> list[Job]:
        return sorted((j for j in self._jobs.values() if j.client_id == client_id),
                      key=lambda j: j.started_at, reverse=True)


jobs = JobManager()


def run_osm_hunt(client_id: int, category_keys: list[str] | None, location_names: list[str] | None,
                 limit: int, dry_run: bool, job: Job | None = None,
                 transport=None) -> dict:
    """Query OpenStreetMap for the client's target categories in each target location."""
    with SessionLocal() as db:
        client = db.get(Client, client_id)
        targeting = client_targeting(client)
        cats = [c for c in targeting.categories if c.osm_filters and
                (not category_keys or c.key in category_keys)]
        locs = [l for l in targeting.locations if l.bbox and
                (not location_names or l.name in location_names)]
        if not cats:
            raise ValueError("None of the chosen categories has OpenStreetMap filters configured")
        if not locs:
            raise ValueError("None of the chosen locations has a map area (bbox) configured")
        filters = sorted({f for c in cats for f in c.osm_filters})
        source = None if dry_run else get_or_create_source(
            db, client, SourceType.PUBLIC_DIRECTORY, "OpenStreetMap (Overpass API)",
            url="https://www.openstreetmap.org", terms_notes=osm.ATTRIBUTION)
        counts = {"found": 0, "created": 0, "merged": 0, "duplicate": 0, "skipped": 0, "error": 0}
        preview, seen_ids = [], set()
        url = get_settings().overpass_url or osm.DEFAULT_OVERPASS_URL
        with osm.OverpassClient(url, transport=transport) as api:
            for n, loc in enumerate(locs, start=1):
                if job:
                    job.progress = f"Searching {loc.name} ({n}/{len(locs)})"
                elements = api.run(osm.build_query(filters, loc.bbox, limit))
                for el in elements:
                    key = (el.get("type"), el.get("id"))
                    if key in seen_ids:
                        continue
                    seen_ids.add(key)
                    cand = osm.to_candidate(el, cats, loc)
                    if not cand:
                        counts["skipped"] += 1
                        continue
                    counts["found"] += 1
                    if dry_run:
                        if len(preview) < 200:
                            preview.append({"name": cand.name, "category": cand.category,
                                            "area": cand.area, "phones": cand.phones,
                                            "website": cand.website,
                                            "source_url": cand.source_url})
                        continue
                    warnings: list[str] = []
                    contacts = _valid_contacts(
                        [("phone", p, cand.source_url) for p in cand.phones] +
                        [("whatsapp", p, cand.source_url) for p in cand.whatsapps] +
                        [("email", e, cand.source_url) for e in cand.emails], warnings)
                    try:
                        data = BusinessCreate(
                            name=cand.name, category=cand.category, website=cand.website,
                            address=cand.address, area=cand.area, emirate=cand.emirate,
                            brands=cand.brands or None, source_id=source.id,
                            source_url=cand.source_url, contacts=contacts[:20],
                            notes=f"Found on OpenStreetMap. {osm.ATTRIBUTION}")
                    except ValidationError:
                        counts["error"] += 1
                        continue
                    out = save_business(db, client, data, on_duplicate="merge")
                    if out.status == "error" and data.website:
                        data.website = None  # malformed website tag: retry without it
                        out = save_business(db, client, data, on_duplicate="merge")
                    counts[out.status] += 1
                db.commit()
        if source:
            source.last_run_at = utcnow()
            source.records_found += counts["created"]
        agent_log(db, client_id, AgentName.BUSINESS_HUNTER, "osm_hunt",
                  ("Preview: " if dry_run else "") +
                  f"OpenStreetMap hunt in {', '.join(l.name for l in locs)}: "
                  f"{counts['found']} matching businesses, {counts['created']} new, "
                  f"{counts['merged']} merged", details={
                      "categories": [c.key for c in cats], "locations": [l.name for l in locs],
                      "dry_run": dry_run, **counts})
        db.commit()
        return {"counts": counts, "dry_run": dry_run, "preview": preview,
                "attribution": osm.ATTRIBUTION,
                "categories": [c.key for c in cats], "locations": [l.name for l in locs]}


def log_job_failure(client_id: int, kind: str, error: str) -> None:
    with SessionLocal() as db:
        agent_log(db, client_id, AgentName.BUSINESS_HUNTER, kind, f"Failed: {error}",
                  level=LogLevel.ERROR)
        db.commit()

