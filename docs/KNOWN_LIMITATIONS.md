# Known limitations (Version 1)

## AI and languages
- **Hindi from the local AI is unreliable.** qwen3:8b often writes awkward or wrong Hindi (measured, see `docs/LOCAL_AI.md`). Hindi follow-ups use the hand-written templates by default, and Hindi AI drafts always carry a review warning. A Hindi speaker should check any AI-written Hindi.
- **Arabic AI drafts are fluent but not perfect.** Occasional transliterated names or invented suggestions (e.g. "arrange a visit") are flagged or corrected automatically, but every AI draft still needs a person's approval.
- **Speed:** AI drafts take 10–20 s in English and Arabic and 25–45 s in Hindi; business analyses take 30–40 s each on a PC with a small GPU. Without a graphics card, expect 2–3× longer, or choose qwen2.5:3b.
- The automatic draft checks catch common invented claims, not all of them. Approval by a person is the real safeguard.

## Finding businesses
- **OpenStreetMap has few contact details.** It is good for finding businesses; contacts come from official websites, your CSV lists and manual research.
- Only websites whose robots.txt allows it are read; some company sites refuse automated reading.
- Websites that need JavaScript to show their contact details cannot be read. Pages are not rendered in a browser, by design.
- There are no scrapers for specific directory websites (Google Maps, Yellow Pages, …), because their terms do not allow it.
- Map areas (map boxes) for target locations are approximate rectangles.

## WhatsApp
- **Version 1 is manual**: the app opens WhatsApp with the message filled in, and a person presses Send. Delivery, read receipts and replies are not detected automatically; you record them with "I pressed Send" and "Record reply".
- The app cannot check which WhatsApp account is logged in on the device; the confirmation tick in Settings is the safeguard.
- Automatic sending requires the official WhatsApp Cloud API (paid, Meta approval, template approval). See `docs/WHATSAPP_OUTREACH.md`.

## Products
- Only the **public** WooCommerce Store API is used. Information that is not public (cost prices, exact stock quantities, private products) is not available, and no WordPress login is requested.
- Brand and category are only as good as the store data.
- Model codes are taken from product names; many names contain none.

## System
- **Single PC, local use.** The dashboard listens on this computer only (127.0.0.1). Using it from other PCs or over the internet needs extra work (HTTPS, a server, firewall rules).
- One administrator role: there are no separate user roles or per-user permissions yet.
- The dashboard runs on the Vite development server (as required for http://localhost:5173). It is fine for one PC; a hosted multi-user deployment would serve the built files instead.
- Background jobs (map searches, website checks, AI batches, product sync) run one at a time and are lost if the backend is closed mid-job; restarting the job is safe.
- The browser keeps you signed in for 8 hours (the login token is stored in the browser).
- Database changes are applied by a simple "add missing columns" upgrade. Larger future schema changes may need a proper migration tool.
- Timestamps are stored in UTC and shown in the browser's local time.
