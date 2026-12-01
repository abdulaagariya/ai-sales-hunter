export const LEAD_STATUSES = [
  "NEW", "RESEARCHING", "VERIFIED", "QUALIFIED", "PERMISSION_PENDING", "DRAFT_READY",
  "OPENED", "SENT", "REPLIED", "INTERESTED", "NOT_INTERESTED", "OPTED_OUT",
];

export const AGENTS = {
  business_hunter: "Business Hunter",
  contact_intelligence: "Contact Intelligence",
  business_analyst: "Business Analyst",
  lead_qualifier: "Lead Qualifier",
  proposal_writer: "Sales Proposal Writer",
  whatsapp_outreach: "WhatsApp Outreach Manager",
  followup_manager: "Follow-up Manager",
  product_sync: "Product Intelligence",
  system: "System",
};

export const humanize = (s) =>
  (s || "").toString().replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase())
    .replace(/whatsapp/gi, "WhatsApp");

/** "+971500009999" -> "+971 50 000 9999" (UAE mobile); other numbers are returned unchanged. */
export function fmtPhone(v) {
  const d = (v || "").replace(/\D/g, "");
  const m = /^971(5\d)(\d{3})(\d{4})$/.exec(d);
  return m ? `+971 ${m[1]} ${m[2]} ${m[3]}` : v || "";
}

// Timestamps from the API are naive UTC; show them in the viewer's local time.
export function toDate(v) {
  if (!v) return null;
  const s = /[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : `${v}Z`;
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function fmtDate(v, withTime = false) {
  const d = toDate(v);
  if (!d) return "—";
  return d.toLocaleString(undefined, withTime
    ? { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }
    : { day: "2-digit", month: "short", year: "numeric" });
}

export function timeAgo(v) {
  const d = toDate(v);
  if (!d) return "—";
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  const days = Math.round(h / 24);
  return days < 30 ? `${days} d ago` : fmtDate(v);
}

export const fmtNumber = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString());

export function fmtAED(n) {
  if (n === null || n === undefined || n === "") return "—";
  return `AED ${Number(n).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

/** Convert a local datetime-input value to an ISO string for the API (UTC). */
export function localInputToIso(value) {
  if (!value) return null;
  return new Date(value).toISOString().slice(0, 19);
}

export function isoToLocalInput(v) {
  const d = toDate(v);
  if (!d) return "";
  const pad = (x) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
