import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel, categoryOptions, EMIRATES } from "../lib/client-helpers";
import {
  fmtAED, fmtDate, humanize, isoToLocalInput, LEAD_STATUSES, localInputToIso, timeAgo,
} from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import {
  Async, Badge, Button, Card, ConfirmButton, EmptyState, Field, InlineError, KeyValue, Modal,
  PageHeader, Select, StatusBadge, Table, TempBadge,
} from "../components/ui";

const splitList = (s) => s.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);

export default function BusinessProfile() {
  const { id } = useParams();
  const state = useApi(() => api(`/api/businesses/${id}`), [id]);
  return (
    <Async state={state}>
      {(b) => <Profile b={b} reload={state.reload} />}
    </Async>
  );
}

function Profile({ b, reload }) {
  const { client, toast } = useApp();
  const navigate = useNavigate();
  const act = useAction();
  const [editing, setEditing] = useState(false);
  const [optOut, setOptOut] = useState(false);

  const run = (label, fn) => act.run(async () => {
    const r = await fn();
    toast(label(r));
    reload();
  });

  const optedOut = b.lead?.status === "OPTED_OUT";
  return (
    <>
      <div className="mb-2 text-sm"><Link to="/leads" className="link">← Lead Management</Link></div>
      <PageHeader
        title={b.name}
        subtitle={`${categoryLabel(client, b.category)} · ${[b.area, b.emirate].filter(Boolean).join(", ") || "Location unknown"}`}
        actions={
          <>
            <Button variant="secondary" size="sm" icon="refresh" busy={act.busy} disabled={optedOut}
              onClick={() => run((r) => `Score ${r.score} (${r.temperature})`, () => api(`/api/intelligence/businesses/${b.id}/score`, { method: "POST" }))}>Re-score</Button>
            <Button variant="secondary" size="sm" icon="hunt" busy={act.busy} disabled={!b.website || optedOut}
              title={b.website ? "Check the official website for published contacts" : "No website on record"}
              onClick={() => run((r) => r.status === "enriched" ? `Website checked: +${r.contacts_added} contacts, ${r.contacts_confirmed} confirmed` : r.message,
                () => api(`/api/intelligence/businesses/${b.id}/enrich`, { method: "POST" }))}>Check website</Button>
            <Button variant="secondary" size="sm" icon="download"
              onClick={() => download(`/api/businesses/${b.id}/export`, `business-${b.id}.json`).catch((e) => toast(e.message, "error"))}>Export data</Button>
            {!optedOut && b.lead?.status !== "NOT_INTERESTED" && (
              <Link to={`/outreach/${b.id}`}><Button size="sm" icon="whatsapp">Outreach</Button></Link>)}
            <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>Edit</Button>
            {!optedOut && <Button variant="danger" size="sm" onClick={() => setOptOut(true)}>Opt out</Button>}
            <ConfirmButton confirmLabel="Delete permanently" onConfirm={async () => {
              await api(`/api/businesses/${b.id}`, { method: "DELETE" });
              toast("Business deleted");
              navigate("/leads");
            }}>Delete</ConfirmButton>
          </>
        } />
      <InlineError message={act.error} />
      {b.is_demo && (
        <div className="mb-4 rounded-lg border border-warm/40 bg-warm/10 px-4 py-3 text-sm text-warm">
          DEMO business: fictional sample data. Drafts can be written, but chats and emails can never be opened.
        </div>
      )}
      {optedOut && (
        <div className="mb-4 rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger">
          This business opted out. Its contacts are suppressed and no outreach or follow-up is possible.
        </div>
      )}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <DetailsCard b={b} />
          <ContactsCard b={b} reload={reload} />
          <AnalysisCard b={b} reload={reload} />
          <ScoreCard b={b} />
          <TimelineCard b={b} />
        </div>
        <div className="space-y-6">
          <LeadCard b={b} reload={reload} />
          {b.brand_fit && client.brands?.length > 0 && <BrandFitCard b={b} />}
          <ProductsToOffer b={b} />
          <ConsentCard b={b} reload={reload} />
          <FollowupsCard b={b} reload={reload} />
          <OpportunitiesCard b={b} />
        </div>
      </div>
      {editing && <EditModal b={b} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); }} />}
      {optOut && <OptOutModal b={b} onClose={() => setOptOut(false)} onDone={() => { setOptOut(false); reload(); }} />}
    </>
  );
}

function DetailsCard({ b }) {
  return (
    <Card title="Business details">
      <KeyValue items={[
        ["Website", b.website ? <a href={b.website} target="_blank" rel="noopener noreferrer" className="link">{b.website}</a> : null],
        ["Address", b.address],
        ["Brands mentioned", b.brands?.join(", ")],
        ["Products mentioned", b.product_categories?.join(", ")],
        ["Description (from their website)", b.description],
        ["Source", b.source_url ? <a href={b.source_url} target="_blank" rel="noopener noreferrer" className="link break-all">{b.source_url}</a> : null],
        ["Business verified", b.verified_at ? fmtDate(b.verified_at) : "Not yet"],
        ["Website last checked", b.enriched_at ? fmtDate(b.enriched_at, true) : "Never"],
        ["Added", fmtDate(b.created_at, true)],
        ["Notes", b.notes],
      ]} />
    </Card>
  );
}

function ContactsCard({ b, reload }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ contact_type: "phone", value: "", source_url: "" });
  const act = useAction();
  const add = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api(`/api/businesses/${b.id}/contacts`, { method: "POST", body: { ...form, source_url: form.source_url || null } });
      setForm({ ...form, value: "", source_url: "" });
      toast("Contact added");
      reload();
    });
  };
  return (
    <Card title="Published contacts" bodyClass="p-0">
      {b.contacts.length === 0 ? <EmptyState title="No contacts" message="Add a published business contact, or use “Check website”." /> : (
        <Table>
          <thead><tr><th className="th">Type</th><th className="th">Contact</th><th className="th">Status</th><th className="th">Found on</th><th className="th" /></tr></thead>
          <tbody className="divide-y divide-line">
            {b.contacts.map((c) => (
              <tr key={c.id}>
                <td className="td">{humanize(c.contact_type)}</td>
                <td className="td font-medium text-strong">{c.display_value}</td>
                <td className="td space-x-1 whitespace-nowrap">
                  {c.verified_at ? <Badge tone="brand">Confirmed {fmtDate(c.verified_at)}</Badge> : <Badge>Unconfirmed</Badge>}
                  {c.is_suppressed && <Badge tone="danger">Suppressed</Badge>}
                </td>
                <td className="td max-w-[220px] truncate text-xs">{c.source_url ? <a className="link" href={c.source_url} target="_blank" rel="noopener noreferrer">{c.source_url.replace(/^https?:\/\//, "")}</a> : "—"}</td>
                <td className="td whitespace-nowrap text-right">
                  {!c.verified_at && <Button size="sm" variant="ghost" onClick={() => act.run(async () => {
                    await api(`/api/businesses/${b.id}/contacts/${c.id}/verify`, { method: "POST" }); reload(); })}>Mark confirmed</Button>}
                  <ConfirmButton confirmLabel="Remove" onConfirm={() => act.run(async () => {
                    await api(`/api/businesses/${b.id}/contacts/${c.id}`, { method: "DELETE" }); reload(); })}>Remove</ConfirmButton>
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <form onSubmit={add} className="grid grid-cols-1 gap-2 border-t border-line p-4 sm:grid-cols-[130px_1fr_1fr_auto]">
        <Select value={form.contact_type} onChange={(v) => setForm({ ...form, contact_type: v })} options={["phone", "whatsapp", "email"]} aria-label="Contact type" />
        <input className="input" placeholder={form.contact_type === "email" ? "sales@company.example.com" : "+971 50 123 4567"} value={form.value}
          onChange={(e) => setForm({ ...form, value: e.target.value })} required aria-label="Contact value" />
        <input className="input" placeholder="Where it is published (URL)" value={form.source_url}
          onChange={(e) => setForm({ ...form, source_url: e.target.value })} aria-label="Source URL" />
        <Button type="submit" busy={act.busy} icon="plus">Add</Button>
        <div className="sm:col-span-4"><InlineError message={act.error} /></div>
      </form>
    </Card>
  );
}

const KIND_TONE = { reply: "text-brand", message: "text-brand", consent: "text-warm", status: "text-strong", note: "text-strong" };

function TimelineCard({ b }) {
  const { toast } = useApp();
  const tl = useApi(() => api(`/api/businesses/${b.id}/timeline`), [b.id, b.updated_at, b.lead?.updated_at]);
  const [note, setNote] = useState("");
  const act = useAction();
  const add = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api(`/api/businesses/${b.id}/notes`, { method: "POST", body: { body: note } });
      setNote("");
      toast("Note added");
      tl.reload();
    });
  };
  const remove = (id) => act.run(async () => { await api(`/api/businesses/${b.id}/notes/${id}`, { method: "DELETE" }); tl.reload(); });
  return (
    <Card title="Activity timeline">
      <form onSubmit={add} className="mb-4 flex flex-col gap-2 sm:flex-row">
        <input className="input" placeholder="Add a note (call outcome, meeting, …)" value={note} onChange={(e) => setNote(e.target.value)} required aria-label="New note" />
        <Button type="submit" variant="secondary" busy={act.busy}>Add note</Button>
      </form>
      <InlineError message={act.error} />
      <Async state={tl} empty={(d) => d.length === 0} emptyTitle="No activity yet">
        {(events) => (
          <ol className="relative space-y-4 border-l border-line pl-5">
            {events.map((e, i) => (
              <li key={`${e.at}-${i}`} className="relative">
                <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-bg bg-brand/70" />
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className={`text-sm font-medium ${KIND_TONE[e.kind] || "text-ink"}`}>{e.title}</span>
                  <span className="text-xs text-muted">{fmtDate(e.at, true)}{e.by ? ` · ${e.by}` : ""}</span>
                </div>
                {e.detail && <p className="mt-0.5 whitespace-pre-wrap text-xs text-ink">{e.detail.length > 400 ? `${e.detail.slice(0, 400)}…` : e.detail}</p>}
                {e.kind === "note" && e.ref.note_id && (
                  <button className="mt-1 text-xs text-muted hover:text-danger" onClick={() => remove(e.ref.note_id)}>Delete note</button>
                )}
              </li>
            ))}
          </ol>
        )}
      </Async>
    </Card>
  );
}

function ScoreCard({ b }) {
  const hist = useApi(() => api(`/api/intelligence/businesses/${b.id}/scores`), [b.id, b.lead?.score]);
  return (
    <Card title="Lead score explained">
      <Async state={hist} empty={(h) => h.length === 0} emptyTitle="Not scored yet" emptyMessage="Use “Re-score” to calculate the score.">
        {(h) => {
          const latest = h[0];
          return (
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <span className="text-3xl font-semibold text-strong">{latest.score}</span>
                <TempBadge value={latest.temperature} />
                <span className="text-xs text-muted">scored {timeAgo(latest.created_at)} · {latest.scored_by}</span>
              </div>
              <ul className="space-y-2">
                {latest.breakdown.factors.map((f) => (
                  <li key={f.factor} className="text-sm">
                    <div className="flex justify-between gap-3">
                      <span className={f.points > 0 ? "text-strong" : f.points < 0 ? "text-danger" : "text-muted"}>{f.detail}</span>
                      <span className="whitespace-nowrap text-muted">{f.points > 0 ? `+${f.points}` : f.points}{f.max_points ? ` / ${f.max_points}` : ""}</span>
                    </div>
                    {f.max_points > 0 && (
                      <div className="mt-1 h-1.5 rounded-full bg-surface2">
                        <div className="h-1.5 rounded-full bg-brand" style={{ width: `${Math.max(0, (f.points / f.max_points) * 100)}%` }} />
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              {latest.breakdown.notes?.length > 0 && <p className="text-xs text-warm">{latest.breakdown.notes.join(" ")}</p>}
              {h.length > 1 && (
                <details className="text-sm">
                  <summary className="cursor-pointer text-muted">History ({h.length})</summary>
                  <ul className="mt-2 space-y-1 text-xs text-ink">
                    {h.map((x) => <li key={x.id}>{fmtDate(x.created_at, true)} — {x.score} {x.temperature}</li>)}
                  </ul>
                </details>
              )}
            </div>
          );
        }}
      </Async>
    </Card>
  );
}

function AnalysisCard({ b, reload }) {
  const { toast } = useApp();
  const act = useAction();
  const a = b.ai_analysis;
  return (
    <Card title="AI business analysis" actions={
      <Button size="sm" icon="sparkle" busy={act.busy} disabled={b.lead?.status === "OPTED_OUT"}
        onClick={() => act.run(async () => {
          const r = await api(`/api/intelligence/businesses/${b.id}/analyze`, { method: "POST" });
          toast(r.needs_review ? "Analysis ready — please review the warnings" : "Analysis ready");
          reload();
        })}>{a ? "Re-analyse" : "Analyse"}</Button>}>
      {act.busy && <p className="mb-3 text-sm text-muted">The local AI is working. This takes about 30–40 seconds…</p>}
      <InlineError message={act.error} />
      {!a ? <EmptyState title="No analysis yet" message="The local AI writes a short assessment from the facts collected above." /> : (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={a.wholesale_potential === "high" ? "brand" : a.wholesale_potential === "low" ? "danger" : "neutral"}>
              Wholesale potential: {a.wholesale_potential}</Badge>
            {a.needs_review && <Badge tone="warn">Needs review</Badge>}
            <span className="text-xs text-muted">{a.generated_by} · {timeAgo(a.generated_at)}</span>
          </div>
          <p className="leading-relaxed text-strong">{a.summary}</p>
          {a.partnership_angle && <p className="text-ink"><span className="text-muted">Suggested angle: </span>{a.partnership_angle}</p>}
          {a.warnings?.length > 0 && (
            <ul className="list-disc space-y-1 rounded-lg border border-warm/30 bg-warm/5 py-2 pl-8 pr-3 text-xs text-warm">
              {a.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          )}
          {a.evidence?.length > 0 && (
            <details><summary className="cursor-pointer text-xs text-muted">Evidence used</summary>
              <ul className="mt-2 list-disc pl-5 text-xs text-ink">{a.evidence.map((e) => <li key={e}>{e}</li>)}</ul></details>
          )}
        </div>
      )}
    </Card>
  );
}

function LeadCard({ b, reload }) {
  const { toast } = useApp();
  const lead = b.lead;
  const [form, setForm] = useState({ status: lead?.status, notes: lead?.notes || "", interests: (lead?.product_interests || []).join(", ") });
  const act = useAction();
  if (!lead) return null;
  const save = () => act.run(async () => {
    await api(`/api/leads/${lead.id}`, { method: "PATCH", body: {
      status: form.status, notes: form.notes || null, product_interests: splitList(form.interests) } });
    toast("Lead updated");
    reload();
  });
  return (
    <Card title="Lead (CRM)">
      <div className="mb-3 flex items-center gap-2"><StatusBadge value={lead.status} /><TempBadge value={lead.temperature} />
        {lead.score !== null && <span className="text-sm text-muted">Score {lead.score}</span>}</div>
      <div className="space-y-3">
        <Field label="Status"><Select value={form.status} onChange={(v) => setForm({ ...form, status: v })} options={LEAD_STATUSES} /></Field>
        <Field label="Product interests" hint="Comma-separated"><input className="input" value={form.interests} onChange={(e) => setForm({ ...form, interests: e.target.value })} /></Field>
        <Field label="Notes"><textarea className="input min-h-[90px]" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
        <InlineError message={act.error} />
        <Button busy={act.busy} onClick={save} className="w-full">Save lead</Button>
        <p className="text-xs text-muted">Last contact: {fmtDate(lead.last_contact_at)} · Next follow-up: {fmtDate(lead.next_followup_at, true)}</p>
      </div>
    </Card>
  );
}

function BrandFitCard({ b }) {
  const { client } = useApp();
  const fits = b.brand_fit || [];
  return (
    <Card title="Brand fit" actions={<Link to={`/outreach/${b.id}`} className="link text-xs">Write proposal</Link>}>
      {fits.length === 0 ? <p className="text-sm text-muted">None of {client.brands.map((x) => x.name).join(", ")} clearly fits this business.</p> : (
        <ul className="space-y-3">
          {fits.map((f, i) => (
            <li key={f.key}>
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="font-medium text-strong">{f.name}{f.priority === "high" && <span className="ml-1 text-brand" title="high-priority brand">★</span>}
                  {i === 0 && <span className="ml-2"><Badge tone="brand">Recommended</Badge></span>}</span>
                <span className="text-xs text-muted">{f.score}/100 · {f.priority} priority{f.authorized_dealer ? " · authorised dealer" : ""}</span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-surface2"><div className="h-1.5 rounded-full bg-brand" style={{ width: `${f.score}%` }} /></div>
              <div className="mt-1 text-xs text-ink">{f.reasons.join("; ")}</div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ProductsToOffer({ b }) {
  const state = useApi(() => api(`/api/products/matches/${b.id}`), [b.id, b.updated_at]);
  return (
    <Card title="Products to offer" actions={<Link to="/products" className="link text-xs">Catalog</Link>}>
      <Async state={state} empty={(d) => d.length === 0} emptyTitle="No matching products"
        emptyMessage="Matches appear when this business mentions brands or product types that are in your catalog.">
        {(items) => (
          <ul className="space-y-3">
            {items.map((p) => (
              <li key={p.id} className="flex gap-3">
                {p.image_url ? <img src={p.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-10 w-10 shrink-0 rounded bg-white object-contain" />
                  : <div className="h-10 w-10 shrink-0 rounded bg-surface2" />}
                <div className="min-w-0 text-sm">
                  {p.product_url ? <a className="line-clamp-2 font-medium text-strong hover:text-brand" title={p.name} href={p.product_url} target="_blank" rel="noopener noreferrer">{p.name}</a>
                    : <span className="line-clamp-2 font-medium text-strong" title={p.name}>{p.name}</span>}
                  <div className="text-xs text-muted">{[p.brand, p.category].filter(Boolean).join(" · ")}{p.availability === "out_of_stock" ? " · out of stock" : ""}</div>
                  <div className="text-xs text-ink">{p.reasons.join("; ")}</div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Async>
      <p className="mt-3 text-xs text-muted">For your reference only. Prices and stock are never added to messages automatically.</p>
    </Card>
  );
}

function ConsentCard({ b, reload }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ channel: "whatsapp", status: "granted", basis: "", evidence: "" });
  const act = useAction();
  const submit = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api(`/api/businesses/${b.id}/consent`, { method: "POST", body: { ...form, evidence: form.evidence || null } });
      setForm({ ...form, basis: "", evidence: "" });
      toast("Consent recorded");
      reload();
    });
  };
  const tone = (s) => (s === "granted" ? "brand" : s === "denied" || s === "withdrawn" ? "danger" : s === "pending" ? "warn" : "neutral");
  return (
    <Card title="Consent">
      <div className="mb-4 flex flex-wrap gap-2">
        {Object.entries(b.consent_status).map(([ch, s]) => <Badge key={ch} tone={tone(s)}>{humanize(ch)}: {s}</Badge>)}
      </div>
      <p className="mb-3 text-xs text-muted">WhatsApp marketing messages need recorded opt-in. Without it, only a permission request can be prepared.</p>
      <form onSubmit={submit} className="space-y-2">
        <div className="grid grid-cols-2 gap-2">
          <Select value={form.channel} onChange={(v) => setForm({ ...form, channel: v })} options={["whatsapp", "email", "phone"]} aria-label="Channel" />
          <Select value={form.status} onChange={(v) => setForm({ ...form, status: v })} options={["granted", "pending", "denied", "withdrawn"]} aria-label="Consent status" />
        </div>
        <input className="input" placeholder="How was it obtained? e.g. Replied YES on WhatsApp" value={form.basis}
          onChange={(e) => setForm({ ...form, basis: e.target.value })} required minLength={3} aria-label="Basis" />
        <input className="input" placeholder="Evidence (optional)" value={form.evidence} onChange={(e) => setForm({ ...form, evidence: e.target.value })} aria-label="Evidence" />
        <InlineError message={act.error} />
        <Button type="submit" variant="secondary" busy={act.busy} className="w-full">Record consent</Button>
      </form>
      {b.consent_records.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-muted">History ({b.consent_records.length})</summary>
          <ul className="mt-2 space-y-1 text-ink">
            {b.consent_records.map((r) => <li key={r.id}>{fmtDate(r.recorded_at, true)} · {r.channel} {r.status} — {r.basis} ({r.recorded_by})</li>)}
          </ul>
        </details>
      )}
    </Card>
  );
}

function FollowupsCard({ b, reload }) {
  const { toast } = useApp();
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  const act = useAction();
  const blocked = ["OPTED_OUT", "NOT_INTERESTED"].includes(b.lead?.status);
  const list = useApi(() => api("/api/followups", { query: { lead_id: b.lead?.id } }), [b.id, b.lead?.next_followup_at]);
  const mine = list.data || [];
  const add = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api("/api/followups", { method: "POST", body: { lead_id: b.lead.id, due_at: localInputToIso(due), note: note || null } });
      setDue(""); setNote(""); toast("Follow-up scheduled"); reload(); list.reload();
    });
  };
  const update = (f, status) => act.run(async () => {
    await api(`/api/followups/${f.id}`, { method: "PATCH", body: { status } }); reload(); list.reload();
  });
  return (
    <Card title="Follow-ups">
      {mine.length === 0 ? <p className="mb-3 text-sm text-muted">No follow-ups.</p> : (
        <ul className="mb-3 space-y-2">
          {mine.map((f) => (
            <li key={f.id} className="rounded-lg border border-line px-3 py-2 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="text-strong">{fmtDate(f.due_at, true)}</span>
                <Badge tone={f.status === "pending" ? "warn" : f.status === "done" ? "brand" : "neutral"}>{f.status}</Badge>
              </div>
              {f.note && <div className="mt-1 text-ink">{f.note}</div>}
              {f.cancel_reason && <div className="mt-1 text-xs text-muted">{f.cancel_reason}</div>}
              {f.status === "pending" && (
                <div className="mt-2 flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => update(f, "done")}>Done</Button>
                  <Button size="sm" variant="ghost" onClick={() => update(f, "cancelled")}>Cancel</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {blocked ? <p className="text-xs text-muted">Follow-ups are disabled for {humanize(b.lead.status)} leads.</p> : (
        <form onSubmit={add} className="space-y-2">
          <input className="input" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} required aria-label="Due date" />
          <input className="input" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Note" />
          <InlineError message={act.error} />
          <Button type="submit" variant="secondary" busy={act.busy} className="w-full">Schedule follow-up</Button>
        </form>
      )}
    </Card>
  );
}

function OpportunitiesCard({ b }) {
  const { toast } = useApp();
  const state = useApi(() => api("/api/opportunities", { query: { lead_id: b.lead?.id } }), [b.lead?.id]);
  const [form, setForm] = useState({ title: "", estimated_value_aed: "", stage: "prospecting" });
  const act = useAction();
  const add = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api("/api/opportunities", { method: "POST", body: {
        lead_id: b.lead.id, title: form.title, stage: form.stage,
        estimated_value_aed: form.estimated_value_aed === "" ? null : form.estimated_value_aed } });
      setForm({ title: "", estimated_value_aed: "", stage: "prospecting" });
      toast("Opportunity added");
      state.reload();
    });
  };
  const setStage = (o, stage) => act.run(async () => {
    await api(`/api/opportunities/${o.id}`, { method: "PATCH", body: { stage } }); state.reload();
  });
  return (
    <Card title="Sales opportunities">
      <Async state={state} empty={(d) => d.length === 0} emptyTitle="No opportunities" emptyMessage="Track a deal once the business shows interest.">
        {(list) => (
          <ul className="mb-3 space-y-2">
            {list.map((o) => (
              <li key={o.id} className="rounded-lg border border-line px-3 py-2 text-sm">
                <div className="font-medium text-strong">{o.title}</div>
                <div className="mt-1 flex items-center justify-between gap-2">
                  <span className="text-xs text-muted">{fmtAED(o.estimated_value_aed)} (your estimate)</span>
                  <Select className="max-w-[9rem] py-1 text-xs" value={o.stage} onChange={(v) => setStage(o, v)}
                    options={["prospecting", "proposal", "negotiation", "won", "lost"]} aria-label="Stage" />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Async>
      <form onSubmit={add} className="mt-3 space-y-2">
        <input className="input" placeholder="Opportunity title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required minLength={3} aria-label="Title" />
        <input className="input" type="number" min="0" step="0.01" placeholder="Estimated value (AED, optional)" value={form.estimated_value_aed}
          onChange={(e) => setForm({ ...form, estimated_value_aed: e.target.value })} aria-label="Estimated value" />
        <InlineError message={act.error} />
        <Button type="submit" variant="secondary" busy={act.busy} className="w-full">Add opportunity</Button>
      </form>
    </Card>
  );
}

function EditModal({ b, onClose, onSaved }) {
  const { client, toast } = useApp();
  const [f, setF] = useState({
    name: b.name, category: b.category, website: b.website || "", address: b.address || "", area: b.area || "",
    emirate: b.emirate || "", brands: (b.brands || []).join(", "), products: (b.product_categories || []).join(", "),
    description: b.description || "", notes: b.notes || "", mark_verified: false,
  });
  const act = useAction();
  const save = () => act.run(async () => {
    await api(`/api/businesses/${b.id}`, { method: "PATCH", body: {
      name: f.name, category: f.category, website: f.website || null, address: f.address || null, area: f.area || null,
      emirate: f.emirate || null, brands: splitList(f.brands), product_categories: splitList(f.products),
      description: f.description || null, notes: f.notes || null, mark_verified: f.mark_verified } });
    toast("Business updated");
    onSaved();
  });
  const set = (k) => (e) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <Modal open title="Edit business" onClose={onClose} wide footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button busy={act.busy} onClick={save}>Save</Button></>}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Name"><input className="input" value={f.name} onChange={set("name")} /></Field>
        <Field label="Category"><Select value={f.category} onChange={set("category")} options={categoryOptions(client)} /></Field>
        <Field label="Website"><input className="input" value={f.website} onChange={set("website")} /></Field>
        <Field label="Emirate"><Select value={f.emirate} onChange={set("emirate")} options={EMIRATES.map((e) => ({ value: e, label: e }))} placeholder="—" /></Field>
        <Field label="Area"><input className="input" value={f.area} onChange={set("area")} /></Field>
        <Field label="Address"><input className="input" value={f.address} onChange={set("address")} /></Field>
        <Field label="Brands" hint="Comma-separated"><input className="input" value={f.brands} onChange={set("brands")} /></Field>
        <Field label="Products" hint="Comma-separated"><input className="input" value={f.products} onChange={set("products")} /></Field>
        <div className="sm:col-span-2"><Field label="Description"><textarea className="input min-h-[70px]" value={f.description} onChange={set("description")} /></Field></div>
        <div className="sm:col-span-2"><Field label="Notes"><textarea className="input min-h-[70px]" value={f.notes} onChange={set("notes")} /></Field></div>
        <label className="flex items-center gap-2 text-sm text-ink sm:col-span-2">
          <input type="checkbox" checked={f.mark_verified} onChange={(e) => setF({ ...f, mark_verified: e.target.checked })} />
          I have verified these business details today
        </label>
      </div>
      <div className="mt-3"><InlineError message={act.error} /></div>
    </Modal>
  );
}

function OptOutModal({ b, onClose, onDone }) {
  const { toast } = useApp();
  const [reason, setReason] = useState("Requested opt-out");
  const act = useAction();
  const go = () => act.run(async () => {
    const r = await api(`/api/businesses/${b.id}/opt-out`, { method: "POST", body: { reason } });
    toast(`Opted out: ${r.suppressed_contacts} contacts suppressed, ${r.cancelled_followups} follow-ups cancelled`);
    onDone();
  });
  return (
    <Modal open title={`Opt out ${b.name}`} onClose={onClose}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="danger" busy={act.busy} onClick={go}>Opt out</Button></>}>
      <p className="mb-3 text-sm text-ink">All contacts go on the suppression list, consent is withdrawn on every channel, and pending follow-ups are cancelled. This business will not be contacted again.</p>
      <Field label="Reason"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <div className="mt-3"><InlineError message={act.error} /></div>
    </Modal>
  );
}
