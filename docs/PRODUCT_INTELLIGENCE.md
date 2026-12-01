# Product Intelligence

The client's own product range is imported **read-only** and used to suggest what to offer each business.

## Sources (Settings → Product catalog)

| Type | How it works |
|---|---|
| **WooCommerce** | Reads the public WooCommerce **Store API**, `GET <store>/wp-json/wc/store/v1/products?per_page=100&page=N`: the same data any shop visitor sees. No API keys, no WordPress login, no admin endpoints, **GET requests only**. robots.txt, SSRF protection, a polite delay and an honest User-Agent apply, as for all collection. |
| **CSV** | Upload a price list (`name, model, sku, brand, category, price_aed, product_url, image_url, availability`). Re-uploading updates the existing products. |

The production website is never modified, and no passwords are requested or stored.

## What is stored

| Field | Source / rule |
|---|---|
| Name, link, first image, short description | As published (HTML entities decoded) |
| Brand | The store's brand field. Left empty when the store has none (never guessed). |
| Category | Most specific category. Promotional ones ("Best Deals", "New Arrival", "Sale") are ignored. All categories are kept. |
| Price (AED) | Stored only when the store reports **AED**. Sale prices keep the regular price for comparison. Variable products show "Lowest price of the available options". Other currencies are not converted. |
| Availability | In stock, out of stock or on backorder, as published. Products that disappear from the store become **"no longer listed"** and are not deleted. |
| Model | The most specific model code in the product **name** (e.g. `FA607NUG`, `MX532ZE`, `HS08`). Store SKUs are often internal stock codes (`SKU00010`), so they are kept as SKU and never shown as the model. Short line names like "S25" or "A16" are not treated as models. |

## How it is used

- **Products to offer** (business profile): catalog products that fit the business, matched on brands they mention (strongest), their category and what they sell. Whole-word matching only, with a small synonym list ("smartphone" and "mobile" count as phone; "phone" never matches "headphone"). Suggestions are spread across brands. For reference only: prices and stock are never added to messages automatically.
- **Lead scoring:** "Use catalog brands in lead scoring" adds the catalog's brands to the client's brand keywords.
- **AI drafts:** the writer is told which brands are in the current catalog (top 8), so it may say "we supply products from …". It never receives prices or stock, and every AI draft still needs approval.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/products` | List (search, brand, category, availability, sort, pages) |
| `GET /api/products/summary` | Counts, brands, categories, last sync |
| `POST /api/products/sync` | Background read-only WooCommerce sync (progress via `/api/discovery/jobs/{id}`) |
| `POST /api/products/import-csv` | CSV catalog import |
| `POST /api/products/brands-to-scoring` | Add catalog brands to the scoring keywords |
| `GET /api/products/matches/{business_id}` | Products to offer a business |
