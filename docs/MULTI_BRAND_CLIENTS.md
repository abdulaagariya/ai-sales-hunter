# Multi-brand clients

A client can sell several brands. Each brand has its own target customers, and every business is matched to the brand that fits it best.

A sample profile with fictional brands (ExampleAir, ExampleSat, Acme ExampleFit) is defined in `backend/app/services/client_profiles.py`. It is not created automatically; the tests use it, and it is a starting point for your own.

## Brand fit

| Signal | Points |
|---|---|
| The business's category is one of the brand's target customers | +50 |
| Brand keywords in its name, description or products | +10 each, max +30 |
| The business already mentions the brand | +20 |

The best fit appears in the lead table and on the business profile, with reasons. Lead scoring adds a brand-fit factor (default 15 points when a brand clearly fits). Clients without brands are not affected.

## Messages

- `{brand}` is the recommended brand. When no brand fits, it lists all brands.
- `{brand_statement}` is the exact authorised-dealer wording, only for a brand marked as authorised.
- `{also_brands}` is one short line naming other clearly fitting brands.

## Authorised-dealer setting (Settings → Brands)

Every brand starts **not authorised**. Enter authorisation or other approved wording only if it is true. Authorisation-style sentences you have not approved are flagged on drafts, and every AI draft needs approval. The automatic checks do not catch everything.

**Only tick "authorised dealer" if you hold written authorisation from the brand.**

## Brand priority

Each brand has a priority: High, Normal or Low. Among clearly fitting brands, the higher priority is recommended first. A clear fit with a High-priority brand adds +10 to the lead score (scores stay 0–100). Re-score leads after changing priorities. You can filter leads by brand, and the dashboard shows leads by brand.
