# WhatsApp Outreach & Proposal Writer (Version 1: manual sending)

Version 1 is completely free. It uses WhatsApp's official **click-to-chat** links (`https://wa.me/<number>?text=<message>`). The app prepares the message and opens the chat; **a person reads it and presses Send**. There is no WhatsApp Web automation, nothing is sent automatically, and there is no "send to all" button.

## One-time setup (Settings → WhatsApp & messaging)

1. Enter the **dedicated business WhatsApp number** (validated and stored in international format).
2. Tick the confirmation that it is a registered **WhatsApp Business** account and that it, not a personal account, is logged in where chats will open. Chats cannot be opened until this is ticked. **Changing the number clears the confirmation.**
3. Set the daily limit of WhatsApp chats (default 30). This guards against bulk messaging.
4. Review the templates under **Message Templates**: English, Arabic and Hindi, each with a sales introduction, a follow-up and a permission request.

## The flow

```
Compose → (consent check) → Draft (your template, or local AI) → Review / edit → Approve (AI drafts)
       → "Open WhatsApp chat" (consent, limits and number re-checked) → you press Send in WhatsApp
       → "I pressed Send" → follow-up scheduled automatically → "Record reply"
```

| Lead status | When |
|---|---|
| `DRAFT_READY` | A draft exists |
| `OPENED` | The chat was opened with the prepared text |
| `SENT` / `PERMISSION_PENDING` | You confirmed you pressed Send (a permission request leaves the lead waiting for opt-in) |
| `INTERESTED` / `REPLIED` / `NOT_INTERESTED` / `OPTED_OUT` | The reply you recorded |

## Consent rules (enforced by the backend, re-checked when the chat is opened)

| Situation | What can be prepared |
|---|---|
| WhatsApp opt-in **granted** | Any message purpose |
| No WhatsApp opt-in yet (unknown / pending) | **Only a permission request** on WhatsApp. An introduction can go to the published **business email** instead. |
| Consent denied or withdrawn on the channel | Nothing on that channel |
| Contact on the suppression list | Nothing to that contact |
| Lead `OPTED_OUT` or `NOT_INTERESTED` | Nothing at all; follow-ups are cancelled |

Recording the reply "Gave permission" stores a **granted** WhatsApp consent record (with date and evidence). Recording "Asked to stop" runs the full opt-out: all contacts suppressed, consent withdrawn, follow-ups cancelled.

## Drafts

- **Your template** (default): filled with business name, sender, company, category and area. Template drafts do not need extra approval.
- **Local AI** (qwen3:8b): the AI gets only the stored facts, clearly separated into "about us" and "about the recipient". **Every AI draft must be approved by a person** before a chat can be opened. Automatic checks flag:
  - prices, currencies, discounts and percentages
  - stock or delivery claims
  - "authorised / official distributor" claims and brand mentions
  - boasts (leading / largest / best) and claims about other customers
  - promises (free, guaranteed, best price)
  - unfilled placeholders and numbers not in the facts
  - a follow-up that thanks them for a reply they never sent
  - the company name translated or misspelled, and the wrong language or script
- Known place-name slips are corrected automatically (Hindi डुबई → दुबई, Arabic الأوز → القوز).
- An opt-out line ("Reply STOP…") is added to every message if missing.
- **Hindi:** AI Hindi is unreliable (see `docs/LOCAL_AI.md`). Hindi follow-ups default to your template, and Hindi AI drafts always carry a review warning.

### Measured quality (2026-11-20, qwen3:8b, after prompt tightening)

| Language | Result |
|---|---|
| English | Good; no boasts or brand claims in re-tests. Follow-ups are polite but generic. |
| Arabic | Fluent. Occasionally suggests a visit or transliterates names. These are flagged or corrected, so review before approving. |
| Hindi | Often awkward or wrong (e.g. "please excuse your email"). Use the Hindi templates. |

Speed: 10–20 s (English and Arabic), 25–45 s (Hindi) per draft.

## Email (permitted alternative channel)

A business email draft produces a `mailto:` link that opens your email app with the subject and body filled in. You send it yourself. Emails go only to the **published business email** and always include an opt-out line.

## Future: WhatsApp Cloud API (Version 2)

The official WhatsApp Business Platform (Cloud API from Meta) allows sending from the server. It needs:

1. A Meta Business account, a verified business, and the dedicated number registered on the Cloud API. A number registered on the Cloud API can no longer be used in the WhatsApp Business app at the same time.
2. **Pre-approved message templates** for business-initiated messages (marketing, utility). Free-form text is only allowed within 24 hours of the customer's last message.
3. Opt-in collected **before** any marketing template is sent. This app already records consent per business and channel, with evidence.
4. Paid, per-conversation or per-message pricing set by Meta (it changes over time; check Meta's current pricing page).

How it would plug in:

- The draft → approve → prepare flow stays. `prepare_message()` in `backend/app/services/outreach.py` would call the Cloud API `POST /{phone-number-id}/messages` with an approved template instead of returning a `wa.me` link.
- Store the access token in `.env` (never in the database or git) and verify webhook signatures (`X-Hub-Signature-256`).
- A webhook endpoint would record delivery, read and reply events. Replies containing STOP would call the existing `opt_out_business()`.
- Keep the daily limit, consent checks and suppression list exactly as they are.
