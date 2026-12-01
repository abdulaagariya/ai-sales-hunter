# AI Sales Hunter

A white-label B2B sales intelligence and lead-generation system that runs **on your own Windows PC**. It finds potential business buyers (the sample setup targets the UAE), collects published business contacts, scores and explains every lead, writes outreach messages in English, Arabic and Hindi, and prepares WhatsApp messages that **you** send.

- No paid AI or scraping services. The optional AI (Ollama + Qwen) runs locally.
- Ships with a fictional sample client, **Demo Electronics**. Change its name, branding, categories, areas, scoring rules and templates in Settings, or add more clients. Each client's data is kept separate.
- Dashboard: http://localhost:5173 · API documentation: http://localhost:8000/docs

![Dashboard](docs/screenshots/dashboard.png)

*All screenshots show fictional demo data.*

## Features

| Area | Highlights |
|---|---|
| Business Hunter | OpenStreetMap search by category and area, company-website reading that respects robots.txt, CSV import with preview and duplicate detection |
| Contact Intelligence | Published business contacts with their source; emails that look personal are skipped during website reading |
| Lead Qualifier | Rule-based 0–100 score with every point explained; HOT / WARM / COLD |
| Business Analyst | AI summaries with automatic fact checks |
| Proposal Writer | English, Arabic and Hindi templates, plus AI drafts that need approval |
| WhatsApp Outreach | Consent-gated click-to-chat links; you press Send; daily limit; opt-outs enforced |
| CRM & Follow-ups | Statuses, filters, bulk actions, timeline, notes, CSV exports |
| Product Intelligence | Read-only sync of a public WooCommerce catalog, or CSV import |
| White-label | Per-client branding, logo, brands, targeting and templates |

Built with FastAPI, SQLite, React, Vite and Tailwind CSS.

| | |
|---|---|
| ![Leads](docs/screenshots/lead-management.png) | ![Business profile](docs/screenshots/business-profile.png) |
| ![Outreach](docs/screenshots/whatsapp-composer.png) | ![Templates](docs/screenshots/message-templates.png) |
| ![Analytics](docs/screenshots/sales-analytics.png) | ![Sign in](docs/screenshots/login.png) |

## Requirements

- Windows 10 or 11
- [Python](https://www.python.org/downloads/) 3.10+ (tick "Add to PATH"); tested with 3.12
- [Node.js](https://nodejs.org/): 22+ recommended. The app also ran on 20.8, with an engine warning from one test library.
- [Ollama](https://ollama.com/download) (optional, for AI features)
- RAM: 8 GB minimum; 16 GB for the default AI model
- Disk: about 1 GB for the app, plus the Ollama installer (about 2 GB to download) and a model (1.9–5.2 GB)

## Setup

1. Download or clone this repository.
2. Double-click **`SETUP.bat`**. It creates `.venv` and installs the Python and dashboard packages.
3. Optional: copy `.env.example` to `.env` to change settings.
4. Optional local AI: install Ollama, then run `ollama pull qwen3:8b` (5.2 GB). On a weaker PC, run `ollama pull qwen2.5:3b` (1.9 GB) and pick it in **Settings → Local AI**. Without a graphics card, expect slow AI drafts.
5. Double-click **`START.bat`**. The browser opens at http://localhost:5173.
6. Create the administrator account with a strong password.

To explore with sample data, open **Settings → Backups & demo data** and load the demo data. Delete it before real use.

To stop, run **`STOP.bat`**. It stops whatever is listening on ports 5173 and 8000.

## Tests

```
.venv\Scripts\python -m pytest -q
cd frontend && npx vitest run
```

Live AI tests are skipped when Ollama is not running.

## Project layout

```
backend/    FastAPI app
frontend/   React + Vite + Tailwind dashboard
tests/      Backend tests (frontend tests are in frontend/src/test/)
scripts/    Environment check, password reset, model comparison, screenshots
docs/       Guides and screenshots
data/       Your database, backups and uploads (ignored by git)
```

## Documentation

- [Local AI](docs/LOCAL_AI.md)
- [Business discovery](docs/BUSINESS_DISCOVERY.md) · [Lead intelligence](docs/LEAD_INTELLIGENCE.md)
- [WhatsApp outreach](docs/WHATSAPP_OUTREACH.md)
- [Product intelligence](docs/PRODUCT_INTELLIGENCE.md) · [Multi-brand clients](docs/MULTI_BRAND_CLIENTS.md)
- [Backup & restore](docs/BACKUP_AND_RESTORE.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [User guide (Hinglish)](docs/USER_GUIDE_HINGLISH.md)

Forgotten password: `.venv\Scripts\python scripts\reset_admin_password.py admin`

## Responsible use

You are responsible for following the privacy, marketing and anti-spam laws that apply to you, the terms of every data source and website you use, and WhatsApp's business policies. Contact only businesses you are allowed to contact, and honour every opt-out. Map data is © OpenStreetMap contributors (ODbL). Brand and product names belong to their owners.

## License

[MIT](LICENSE) © 2026 Abdul Aagariya
