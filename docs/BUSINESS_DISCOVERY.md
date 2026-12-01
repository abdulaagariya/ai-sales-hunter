# Business Hunter: how businesses are discovered

Every discovery method works for the **active client** and uses that client's profile: target categories, locations, keywords and brands. Results go into that client's CRM only, as status `NEW`, with duplicate detection.

## 1. CSV import (manual data)

- `GET /api/discovery/csv/template` downloads a template with an example row.
- `POST /api/discovery/csv/preview` checks a file without saving it. Each row is labelled new, duplicate or error, with the reasons.
- `POST /api/discovery/csv/import` imports the file. `on_duplicate=skip` (default) or `merge` (adds new contacts and fills empty fields on the existing record).

| Rule | Behaviour |
|---|---|
| File | `.csv`, max 5 MB, max 5,000 rows, UTF-8 recommended (Arabic names supported) |
| Columns | Common names are recognised (`Business Name`, `Company`, `Tel`, `Mobile`, `E-mail`…). Unknown columns are ignored and reported. |
| Category | A category key or label from the client profile. Unknown values become `other` (if the client has it) with a warning. |
| Location | Emirate, or an area such as "Deira", which is mapped to its emirate from the profile. |
| Contacts | Several values allowed, separated by `;`. Invalid numbers and emails are skipped with a warning. |
| Personal emails | Imported, but flagged so you can confirm you may use them. |

## 2. Company website analysis

`POST /api/discovery/website` with `{"url": "...", "save": false}` previews what was found. `"save": true` stores it.

What it does:
- Reads the homepage plus up to 4 **same-site** pages linked as Contact, About, Location or Store.
- Collects only what the business publishes: name, general phone numbers, WhatsApp links (`wa.me`, `api.whatsapp.com`), **generic** emails (info@, sales@ …), address (only text that looks like an address), description, and brand and product mentions.
- Suggests a category from the client's keywords. Name, titles and descriptions count more than body text, and a site that covers 5 or more categories gets the client's "general category".
- Each saved contact keeps the page it was found on (`source_url`) and the date it was seen (`verified_at`).

What it never does:
- Fetch pages that robots.txt disallows. If robots.txt is unreachable it fetches nothing.
- Log in, fill forms, run JavaScript, or solve or bypass CAPTCHAs and access restrictions (401/403 stop it).
- Decode protected or obfuscated emails, or collect emails that look personal (e.g. `john.smith@`).
- Follow links to other sites, or read local or private network addresses (SSRF protection, re-checked on every redirect).
- Make requests faster than one per second per site. It also honours `Crawl-delay`.

Every request identifies itself as `AISalesHunter/<version> (local B2B research tool; respects robots.txt …)`.

**Public directories:** use the same endpoint, with the URL of one directory page whose terms allow it. Only that page and its linked same-site contact pages are read. There are no site-specific scrapers and no crawling through page after page of listings.

## 3. OpenStreetMap hunts

`POST /api/discovery/osm/hunt` with `{"categories": [...], "locations": [...], "limit": 100, "dry_run": true}` starts a background job. Follow it with `GET /api/discovery/jobs/{id}`.

- Searches the client's target categories, using the OpenStreetMap filters in the profile (e.g. `shop=mobile_phone`), inside each target location's map box.
- `dry_run: true` (the default) only previews. `false` saves new businesses and merges known ones.
- Only the search (filters and map box) is sent to the public Overpass API. No customer data leaves the PC.
- One search at a time, small areas only (each map box is limited to about 1 square degree), and a result limit per area (max 500).
- Data © OpenStreetMap contributors (ODbL). The attribution is stored on every source record and business note.

OpenStreetMap is good for *finding* businesses and weak for contact details. Contact enrichment is handled by Contact Intelligence.

## Configuring a client for discovery

In the client profile (`targeting`):

```json
{
  "categories": [
    {"key": "hotel", "label": "Hotel", "keywords": ["hotel", "resort"],
     "osm_filters": ["tourism=hotel"]}
  ],
  "locations": [
    {"name": "Dubai Marina", "emirate": "Dubai", "bbox": [25.06, 55.12, 25.10, 55.16]}
  ],
  "general_category": null
}
```

`osm_filters` are `key=value` pairs joined with `+` when all must match (e.g. `shop=wholesale+wholesale=electronics`). The format is validated, so free text cannot be injected into map queries. `bbox` is `[south, west, north, east]`.
