import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel } from "../lib/client-helpers";
import { fmtDate, fmtPhone, humanize, timeAgo } from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import {
  Async, Badge, Button, Card, EmptyState, Field, InlineError, Modal, PageHeader, Select,
  StatusBadge, Table, Tabs, TempBadge, WebsiteLink,
} from "../components/ui";

const LANGS = [{ value: "en", label: "English" }, { value: "ar", label: "Arabic" }, { value: "hi", label: "Hindi" }];
const PURPOSES = [
  { value: "wholesale_partnership", label: "Wholesale partnership" },
  { value: "retail_partnership", label: "Retail partnership" },
  { value: "bulk_order", label: "Bulk orders" },
  { value: "product_sourcing", label: "Product sourcing" },
  { value: "distribution", label: "Distribution opportunity" },
  { value: "followup", label: "Follow-up" },
  { value: "permission_request", label: "Permission request (opt-in)" },
];
const OUTCOMES = [
  { value: "interested", label: "Interested" },
  { value: "permission_granted", label: "Gave permission (opt-in)" },
  { value: "replied", label: "Replied (other)" },
  { value: "not_interested", label: "Not interested" },
  { value: "opted_out", label: "Asked to stop (opt-out)" },
];
const msgTone = { opened: "warn", sent_confirmed: "brand", replied: "brand", cancelled: "neutral" };

/** Open the chat in a new tab. The tab is opened synchronously (before awaiting the API)
 *  so browsers do not block it as a pop-up. */
async function openPrepared(draft, prepare) {
  const isWa = draft.channel === "whatsapp";
  const win = isWa ? window.open("about:blank", "_blank") : null;
  try {
    const msg = await prepare();
    if (isWa && win) {
      win.opener = null;
      win.location.href = msg.url;
    } else if (msg.url) {
      window.location.href = msg.url; // mailto: opens the email app
    }
    return msg;
  } catch (e) {
    win?.close();
    throw e;
  }
}

// ---------------------------------------------------------------- composer

function Readiness({ check, summary, channel }) {
  if (!check) return null;
  const tone = check.allowed ? "brand" : check.permission_request_only ? "warn" : "danger";
  return (
    <div className="space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        <Badge tone={check.recipient ? "brand" : "danger"}>{check.recipient || `No ${channel} contact`}</Badge>
        <Badge tone={tone}>{check.allowed ? "Outreach allowed" : check.permission_request_only ? "Permission request only" : "Blocked"}</Badge>
        {channel === "whatsapp" && (
          <Badge tone={summary?.whatsapp_ready ? "brand" : "danger"}>
            {summary?.whatsapp_ready ? `Sending from ${fmtPhone(summary.business_whatsapp_number)}` : "Business WhatsApp not set up"}
          </Badge>
        )}
        {channel === "whatsapp" && summary && <Badge>{summary.remaining_today} of {summary.daily_limit} chats left today</Badge>}
      </div>
      {check.reasons?.length > 0 && <ul className="list-disc pl-5 text-xs text-ink">{check.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {channel === "whatsapp" && summary && !summary.whatsapp_ready && (
        <p className="text-xs text-warm">Set and confirm the business WhatsApp number in <Link className="underline" to="/settings?tab=messaging">Settings → WhatsApp & messaging</Link> before opening chats.</p>
      )}
    </div>
  );
}

function DraftEditor({ draft, onChanged, onPrepared }) {
  const { toast } = useApp();
  const [body, setBody] = useState(draft.body);
  const [subject, setSubject] = useState(draft.subject || "");
  const act = useAction();
  useEffect(() => { setBody(draft.body); setSubject(draft.subject || ""); }, [draft.id, draft.body, draft.subject]);
  const dirty = body !== draft.body || (subject || "") !== (draft.subject || "");
  const save = () => act.run(async () => {
    await api(`/api/outreach/drafts/${draft.id}`, { method: "PATCH", body: { body, subject: subject || null } });
    toast("Draft saved");
    onChanged();
  });
  const approve = () => act.run(async () => {
    await api(`/api/outreach/drafts/${draft.id}/approve`, { method: "POST" });
    toast("Draft approved");
    onChanged();
  });
  const open = () => act.run(async () => {
    const msg = await openPrepared(draft, () => api(`/api/outreach/drafts/${draft.id}/prepare`, { method: "POST" }));
    toast(draft.channel === "whatsapp" ? "WhatsApp opened. Press Send there, then confirm here." : "Email app opened.");
    onPrepared(msg);
  });
  const blockedByReview = draft.needs_review && draft.status !== "approved";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Badge>{humanize(draft.purpose)}</Badge>
        <Badge>{LANGS.find((l) => l.value === draft.language)?.label}</Badge>
        <Badge>{draft.generated_by === "template" ? "From template" : `AI: ${draft.generated_by}`}</Badge>
        {draft.brand_name && <Badge tone="brand">Brand: {draft.brand_name}</Badge>}
        {draft.also_brands?.length > 0 && <Badge>Also mentions: {draft.also_brands.join(", ")}</Badge>}
        {draft.edited && <Badge>Edited</Badge>}
        {draft.status === "approved" && <Badge tone="brand">Approved by {draft.approved_by}</Badge>}
        {blockedByReview && <Badge tone="warn">Needs review</Badge>}
      </div>
      {draft.warnings?.length > 0 && (
        <ul className="list-disc space-y-1 rounded-lg border border-warm/30 bg-warm/5 py-2 pl-8 pr-3 text-xs text-warm">
          {draft.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
      {draft.channel === "email" && (
        <Field label="Subject"><input className="input" value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
      )}
      <Field label={`Message to ${draft.recipient}`}>
        <textarea className="input min-h-[180px] leading-relaxed" dir={draft.language === "ar" ? "rtl" : "ltr"}
          value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <div className="text-right text-xs text-muted">{body.length} characters</div>
      <InlineError message={act.error} />
      <div className="flex flex-wrap gap-2">
        {dirty && <Button variant="secondary" busy={act.busy} onClick={save}>Save changes</Button>}
        {blockedByReview && !dirty && <Button variant="secondary" busy={act.busy} onClick={approve}>I reviewed it, approve</Button>}
        <Button icon={draft.channel === "whatsapp" ? "whatsapp" : "contact"} busy={act.busy} disabled={dirty || blockedByReview} onClick={open}>
          {draft.channel === "whatsapp" ? "Open WhatsApp chat" : "Open in email app"}
        </Button>
      </div>
      <p className="text-xs text-muted">Nothing is sent automatically. The chat opens with this text; you read it and press Send yourself.</p>
    </div>
  );
}

function ReplyModal({ message, onClose, onDone }) {
  const { toast } = useApp();
  const [outcome, setOutcome] = useState("interested");
  const [summary, setSummary] = useState("");
  const act = useAction();
  const save = () => act.run(async () => {
    const r = await api(`/api/outreach/messages/${message.id}/reply`, { method: "POST", body: { outcome, summary: summary || null } });
    toast(`Reply recorded · lead is now ${humanize(r.lead_status)}`);
    onDone();
  });
  return (
    <Modal open title={`Reply from ${message.business_name}`} onClose={onClose}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button busy={act.busy} onClick={save}>Save reply</Button></>}>
      <div className="space-y-3">
        <Field label="What did they say?"><Select value={outcome} onChange={setOutcome} options={OUTCOMES} /></Field>
        <Field label="Summary (optional)"><textarea className="input min-h-[80px]" value={summary} onChange={(e) => setSummary(e.target.value)} /></Field>
        {outcome === "opted_out" && <p className="text-xs text-danger">All contacts will be suppressed and follow-ups cancelled.</p>}
        {outcome === "permission_granted" && <p className="text-xs text-brand">WhatsApp consent will be recorded as granted, so full messages become possible.</p>}
        <InlineError message={act.error} />
      </div>
    </Modal>
  );
}

export function MessageList({ messages, reload, compact }) {
  const { toast } = useApp();
  const [replyTo, setReplyTo] = useState(null);
  const act = useAction();
  const sent = (m) => act.run(async () => {
    const r = await api(`/api/outreach/messages/${m.id}/sent`, { method: "POST" });
    toast(r.followup_scheduled ? `Marked as sent · follow-up on ${fmtDate(r.followup_scheduled)}` : "Marked as sent");
    reload();
  });
  const cancel = (m) => act.run(async () => { await api(`/api/outreach/messages/${m.id}/cancel`, { method: "POST" }); reload(); });
  if (!messages.length) return <EmptyState title="No messages" />;
  return (
    <>
      <InlineError message={act.error} />
      <ul className="divide-y divide-line">
        {messages.map((m) => (
          <li key={m.id} className="px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0 text-sm">
                {!compact && <Link className="font-medium text-strong hover:text-brand" to={`/outreach/${m.business_id}`}>{m.business_name}</Link>}
                <span className="ml-2 text-xs text-muted">{m.channel} · {humanize(m.purpose)} · {m.recipient}</span>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={msgTone[m.status]}>{humanize(m.status === "sent_confirmed" ? "sent" : m.status)}</Badge>
                <span className="text-xs text-muted">{timeAgo(m.sent_confirmed_at || m.opened_at || m.created_at)}</span>
              </div>
            </div>
            <p className="mt-1 line-clamp-2 text-xs text-ink" dir={m.language === "ar" ? "rtl" : "ltr"}>{m.body}</p>
            {m.reply_summary && <p className="mt-1 text-xs text-brand">Reply ({humanize(m.outcome)}): {m.reply_summary}</p>}
            {!m.reply_summary && m.outcome && <p className="mt-1 text-xs text-brand">Reply: {humanize(m.outcome)}</p>}
            <div className="mt-2 flex flex-wrap gap-2">
              {m.status === "opened" && (
                <>
                  <Button size="sm" busy={act.busy} onClick={() => sent(m)}>I pressed Send</Button>
                  {m.url && m.channel === "whatsapp" && <a href={m.url} target="_blank" rel="noopener noreferrer"><Button size="sm" variant="secondary" icon="external">Open chat again</Button></a>}
                  <Button size="sm" variant="ghost" onClick={() => cancel(m)}>Not sent</Button>
                </>
              )}
              {(m.status === "sent_confirmed" || m.status === "replied") && (
                <Button size="sm" variant="secondary" onClick={() => setReplyTo(m)}>{m.status === "replied" ? "Update reply" : "Record reply"}</Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {replyTo && <ReplyModal message={replyTo} onClose={() => setReplyTo(null)} onDone={() => { setReplyTo(null); reload(); }} />}
    </>
  );
}

export function Composer() {
  const { id } = useParams();
  const { client, toast } = useApp();
  const biz = useApi(() => api(`/api/businesses/${id}`), [id]);
  const summary = useApi(() => api("/api/outreach/summary"), []);
  const [channel, setChannel] = useState("whatsapp");
  const check = useApi(() => api(`/api/outreach/businesses/${id}/check`, { query: { channel } }), [id, channel]);
  const leadId = biz.data?.lead?.id;
  const drafts = useApi(() => (leadId ? api("/api/outreach/drafts", { query: { lead_id: leadId } }) : Promise.resolve([])), [leadId]);
  const messages = useApi(() => (leadId ? api("/api/outreach/messages", { query: { lead_id: leadId } }) : Promise.resolve([])), [leadId]);
  const [language, setLanguage] = useState(client.messaging.default_language);
  const [purpose, setPurpose] = useState("wholesale_partnership");
  const [mode, setMode] = useState("template");
  const [brand, setBrand] = useState("");
  const [selected, setSelected] = useState(null);
  const act = useAction();

  const permissionOnly = channel === "whatsapp" && check.data?.permission_request_only;
  useEffect(() => { if (permissionOnly) setPurpose("permission_request"); }, [permissionOnly]);
  // Hindi follow-ups default to the client's own template (AI Hindi is unreliable).
  useEffect(() => { if (language === "hi" && purpose === "followup") setMode("template"); }, [language, purpose]);
  const current = (drafts.data || []).find((d) => d.id === selected) || (drafts.data || []).find((d) => d.status !== "discarded");

  const generate = () => act.run(async () => {
    const d = await api(`/api/outreach/businesses/${id}/drafts`, { method: "POST", body: { channel, language, purpose, mode, ...(brand ? { brand } : {}) } });
    toast(d.needs_review ? "Draft ready — please review it" : "Draft ready");
    setSelected(d.id);
    drafts.reload();
  });
  const refreshAll = () => { drafts.reload(); messages.reload(); summary.reload(); biz.reload(); check.reload(); };
  const templateMissing = mode === "template" && check.data?.templates?.[language] &&
    !check.data.templates[language][purpose === "followup" ? "followup" : purpose === "permission_request" ? "permission_request" : "sales_intro"];

  return (
    <Async state={biz}>
      {(b) => (
        <>
          <div className="mb-2 text-sm"><Link to="/outreach" className="link">← WhatsApp Outreach</Link></div>
          <PageHeader title={`Outreach: ${b.name}`}
            subtitle={`${categoryLabel(client, b.category)} · ${[b.area, b.emirate].filter(Boolean).join(", ")}`}
            actions={<><StatusBadge value={b.lead?.status} /><TempBadge value={b.lead?.temperature} />
              <Link to={`/businesses/${b.id}`}><Button size="sm" variant="secondary">Business profile</Button></Link></>} />
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-5">
            <div className="space-y-6 xl:col-span-2">
              <Card title="1 · New draft">
                <div className="space-y-4">
                  <Field label="Channel"><Select value={channel} onChange={setChannel} options={[{ value: "whatsapp", label: "WhatsApp" }, { value: "email", label: "Business email" }]} /></Field>
                  {check.loading ? <p className="text-xs text-muted">Checking consent…</p> : check.error ? <InlineError message={check.error.message} /> :
                    <Readiness check={check.data} summary={summary.data} channel={channel} />}
                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Language"><Select value={language} onChange={setLanguage} options={LANGS} /></Field>
                    <Field label="Written by"><Select value={mode} onChange={setMode} options={[{ value: "template", label: "Your template" }, { value: "ai", label: "Local AI" }]} /></Field>
                  </div>
                  {client.brands?.length > 0 && (
                    <Field label="Brand to propose" hint={b.brand_fit?.length ? `Best fit: ${b.brand_fit[0].name} (${b.brand_fit[0].reasons[0]})` : "No brand clearly fits; the message mentions all brands."}>
                      <Select value={brand} onChange={setBrand} placeholder={b.brand_fit?.length ? `Recommended: ${b.brand_fit[0].name}` : "All brands"}
                        options={client.brands.map((x) => ({ value: x.key, label: `${x.priority === "high" ? "★ " : ""}${x.name}${x.authorized_dealer ? " (authorised)" : ""}` }))} />
                    </Field>
                  )}
                  <Field label="Purpose" hint={permissionOnly ? "No WhatsApp opt-in yet: only a permission request is allowed. Use business email for an introduction." : undefined}>
                    <Select value={purpose} onChange={setPurpose} options={permissionOnly ? PURPOSES.filter((p) => p.value === "permission_request") : PURPOSES} />
                  </Field>
                  {mode === "ai" && language === "hi" && <p className="text-xs text-warm">Hindi from the local AI is often inaccurate. A Hindi speaker should review it, or use your Hindi template.</p>}
                  {mode === "ai" && <p className="text-xs text-muted">The AI uses only the facts on record and is checked for prices, discounts, stock or authorisation claims. About 15–40 seconds.</p>}
                  {templateMissing && <p className="text-xs text-warm">No {LANGS.find((l) => l.value === language).label} template for this purpose. Add one in <Link className="underline" to="/templates">Message Templates</Link>.</p>}
                  <InlineError message={act.error} />
                  <Button className="w-full" icon="sparkle" busy={act.busy} disabled={!check.data?.recipient || (!check.data.allowed && !permissionOnly)} onClick={generate}>Write new draft</Button>
                </div>
              </Card>
              <Card title="Message history" bodyClass="p-0">
                <Async state={messages}>{(list) => <MessageList messages={list} reload={refreshAll} compact />}</Async>
              </Card>
            </div>
            <div className="space-y-6 xl:col-span-3">
              <Card title="2 · Review & open" actions={(drafts.data || []).length > 1 && (
                <Select className="py-1 text-xs" value={current?.id || ""} onChange={(v) => setSelected(Number(v))} aria-label="Choose draft"
                  options={drafts.data.filter((d) => d.status !== "discarded").map((d) => ({ value: d.id, label: `#${d.id} · ${humanize(d.purpose)} · ${d.language.toUpperCase()} · ${timeAgo(d.created_at)}` }))} />)}>
                <Async state={drafts}>
                  {() => (current ? <DraftEditor draft={current} onChanged={drafts.reload} onPrepared={() => refreshAll()} />
                    : <EmptyState title="No draft yet" message="Choose the channel, language and purpose, then click “Write draft”." />)}
                </Async>
              </Card>
            </div>
          </div>
        </>
      )}
    </Async>
  );
}

// ---------------------------------------------------------------- overview page

function ComposeList() {
  const { client } = useApp();
  const [q, setQ] = useState("");
  const query = { q, sort: "score", order: "desc", page_size: 25 };
  const state = useApi(() => api("/api/businesses", { query }), [q]);
  return (
    <Card bodyClass="p-0">
      <div className="border-b border-line p-4"><input className="input" placeholder="Find a business…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a business" /></div>
      <Async state={state} empty={(d) => d.total === 0} emptyTitle="No businesses">
        {(d) => (
          <Table>
            <thead><tr><th className="th">Business</th><th className="th">WhatsApp</th><th className="th">Email</th><th className="th">Score</th><th className="th">Status</th><th className="th" /></tr></thead>
            <tbody className="divide-y divide-line">
              {d.items.map((b) => {
                const blocked = ["OPTED_OUT", "NOT_INTERESTED"].includes(b.lead?.status);
                return (
                  <tr key={b.id}>
                    <td className="td"><div className="font-medium text-strong">{b.name}</div><div className="text-xs text-muted">{categoryLabel(client, b.category)}</div>
                      {b.website && <WebsiteLink url={b.website} className="mt-0.5" />}</td>
                    <td className="td whitespace-nowrap text-xs">{b.primary_whatsapp || <span className="text-muted">—</span>}</td>
                    <td className="td max-w-[180px] truncate text-xs">{b.primary_email || <span className="text-muted">—</span>}</td>
                    <td className="td whitespace-nowrap"><span className="mr-1 font-semibold text-strong">{b.lead?.score ?? "—"}</span><TempBadge value={b.lead?.temperature} /></td>
                    <td className="td"><StatusBadge value={b.lead?.status} /></td>
                    <td className="td text-right">
                      {blocked ? <span className="text-xs text-muted">No outreach</span>
                        : (b.primary_whatsapp || b.primary_email)
                          ? <Link to={`/outreach/${b.id}`}><Button size="sm" variant="secondary">Compose</Button></Link>
                          : <span className="text-xs text-muted">No WhatsApp or email</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      </Async>
    </Card>
  );
}

function MessagesTab({ status, emptyTitle, exportable }) {
  const { toast } = useApp();
  const state = useApi(() => api("/api/outreach/messages", { query: { status } }), [status]);
  return (
    <Card bodyClass="p-0" title={exportable ? "Outreach history" : undefined} actions={exportable && (
      <Button size="sm" variant="secondary" icon="download"
        onClick={() => download("/api/outreach/messages/export.csv", "outreach-history.csv").catch((e) => toast(e.message, "error"))}>Export CSV</Button>)}>
      <Async state={state} empty={(d) => d.length === 0} emptyTitle={emptyTitle}>
        {(list) => <MessageList messages={list} reload={state.reload} />}
      </Async>
    </Card>
  );
}

export default function Outreach() {
  const [tab, setTab] = useState("compose");
  const summary = useApi(() => api("/api/outreach/summary"), []);
  return (
    <>
      <PageHeader title="WhatsApp Outreach"
        subtitle="Prepare personalised messages, open them in WhatsApp with one click, and press Send yourself. Consent and opt-outs are checked every time." />
      <Async state={summary}>
        {(s) => (
          <div className={`mb-6 rounded-xl border p-4 text-sm ${s.whatsapp_ready ? "border-line bg-surface" : "border-warm/40 bg-warm/5"}`}>
            {s.whatsapp_ready
              ? <>Chats open from the business account <strong className="text-strong">{fmtPhone(s.business_whatsapp_number)}</strong>. Make sure that account (not a personal one) is logged in on WhatsApp. {s.remaining_today} of {s.daily_limit} chats left today.</>
              : <span className="text-warm">The business WhatsApp number is not set up yet. <Link className="underline" to="/settings?tab=messaging">Set it up in Settings</Link>. You can still write drafts and send business emails.</span>}
          </div>
        )}
      </Async>
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: "compose", label: "Compose" }, { value: "opened", label: "Waiting for Send" },
        { value: "sent_confirmed", label: "Waiting for reply" }, { value: "all", label: "History" }]} />
      {tab === "compose" && <ComposeList />}
      {tab === "opened" && <MessagesTab status="opened" emptyTitle="No chats waiting for you to press Send" />}
      {tab === "sent_confirmed" && <MessagesTab status="sent_confirmed" emptyTitle="No messages waiting for a reply" />}
      {tab === "all" && <MessagesTab status="" emptyTitle="No messages yet" exportable />}
    </>
  );
}
