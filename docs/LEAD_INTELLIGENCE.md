# Contact Intelligence, Business Analyst and Lead Qualifier

All endpoints live under `/api/intelligence`. They work only on the active client's businesses; other clients' records return 404.

## Contact Intelligence

| Endpoint | What it does |
|---|---|
| `POST /validate-contacts` | Re-checks every stored contact and lists invalid and suppressed ones. Nothing is deleted. |
| `POST /businesses/{id}/enrich` | Reads the business's **own website** and adds or confirms the published contacts. |
| `POST /enrich` `{limit, force}` | Background job: enriches businesses that have a website and haven't been enriched yet. |

Rules:
- The only source used is the official website on record, read under the same robots.txt, privacy and SSRF rules as discovery (`docs/BUSINESS_DISCOVERY.md`). Businesses without a website are left as they are. Nothing is guessed or looked up elsewhere.
- Contacts found on the official site get `verified_at` (the date confirmed) and `source_url`. An existing contact found again is marked as confirmed.
- Mobile numbers are **not** treated as WhatsApp unless the business published them as WhatsApp.
- Lead status: `NEW` → `RESEARCHING` while checking → `VERIFIED` once a contact is confirmed on the official site. If the attempt fails, the status goes back to what it was.
- After enrichment the lead is re-scored automatically.

## Lead Qualifier (0–100)

The score is **rule-based** (`rules-v1`) and uses the client's `scoring_rules`, so it is reproducible and every point is explained. The AI is not used for scoring.

| Factor | Default profile |
|---|---|
| Category points | 5–30 depending on category (wholesalers and importers highest) |
| Location points | 4–10 (area is matched before emirate, e.g. Deira 10) |
| Website / phone / published WhatsApp / email | 10 / 5 / 10 / 5 |
| Details confirmed on an official source | 10 |
| Relevant brands mentioned | up to 15 (1 match = 60 %, 2 = 80 %, 3+ = 100 %) |
| Relevant products mentioned | up to 15 (same scaling; plurals match) |
| Poor-fit words in name or description (e.g. furniture, scrap) | −30 |

- HOT ≥ 75, WARM ≥ 40, COLD below (both thresholds are configurable per client). The total is capped at 100.
- A business with **no phone, WhatsApp or email** is capped below WARM, because it can't be contacted yet.
- Contactable WARM or HOT leads move from `NEW`, `RESEARCHING` or `VERIFIED` to `QUALIFIED`. Later statuses are never moved backwards, and opted-out leads are not scored.
- Every scoring is stored in `lead_scores` with its full breakdown. History: `GET /businesses/{id}/scores`.
- Endpoints: `POST /businesses/{id}/score`, `POST /score-all` `{only_unscored}`.

Example explanation:
> Score 98/100 (HOT). Earned: +28 category: Computer wholesaler; +10 located in Deira; +10 website; +5 public business phone; +5 business email; +10 details confirmed on an official source; +15 relevant brands: apple, samsung, lg, hp, dell; +15 relevant products: laptop, camera, accessories, monitor. Missing: no published WhatsApp (0/10).

## Business Analyst (AI)

`POST /businesses/{id}/analyze` (about 30–40 s with qwen3:8b), or `POST /analyze` `{limit, min_score}` as a background job for the best-scoring leads without a summary.

- The AI receives **only stored facts**: name, category, location, website description, brands and products mentioned, contact channels, and any poor-fit words. It also gets the client's own value proposition.
- It does **not** receive our lead score. In testing it misread the score as the business's interest.
- Output: `summary`, `wholesale_potential` (high, medium, low or unknown), `partnership_angle`, `evidence`. The facts used are stored alongside.
- **Fact check:** brands, products or numbers in the AI text that are not in the facts produce warnings and `needs_review: true`.
- **Without AI** (Ollama stopped or model missing) a rule-based summary is produced and labelled `rules (AI unavailable)`.
