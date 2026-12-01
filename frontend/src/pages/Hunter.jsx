import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel, categoryOptions } from "../lib/client-helpers";
import { timeAgo } from "../lib/format";
import { useAction, useApi, useJob } from "../lib/hooks";
import {
  Async, Badge, Button, Card, Field, InlineError, PageHeader, Progress, Select, Table,
} from "../components/ui";

function Checklist({ items, selected, onChange, disabledHint }) {
  const toggle = (v) => onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v]);
  return (
    <div className="grid max-h-56 grid-cols-1 gap-1 overflow-y-auto rounded-lg border border-line bg-surface2/40 p-2 sm:grid-cols-2">
      {items.map((it) => (
        <label key={it.value} className={`flex items-center gap-2 rounded px-2 py-1 text-sm ${it.disabled ? "text-muted" : "text-ink hover:bg-surface2"}`}
          title={it.disabled ? disabledHint : undefined}>
          <input type="checkbox" disabled={it.disabled} checked={selected.includes(it.value)} onChange={() => toggle(it.value)} />
          {it.label}
        </label>
      ))}
    </div>
  );
}

function OsmHunt() {
  const { toast } = useApp();
  const options = useApi(() => api("/api/discovery/options"), []);
  const [cats, setCats] = useState(null);
  const [locs, setLocs] = useState(null);
  const [limit, setLimit] = useState(100);
  const [jobId, setJobId] = useState(null);
  const act = useAction();
  const job = useJob(jobId, (j) => {
    if (j.status === "done") toast(j.result.dry_run ? `Preview: ${j.result.counts.found} businesses found` :
      `Saved ${j.result.counts.created} new businesses (${j.result.counts.merged} merged)`);
    else toast(`Search failed: ${j.error}`, "error");
  });
  const running = job && (job.status === "queued" || job.status === "running");

  const start = (dryRun) => act.run(async () => {
    const j = await api("/api/discovery/osm/hunt", { method: "POST", body: {
      categories: cats, locations: locs, limit: Number(limit), dry_run: dryRun } });
    setJobId(j.id);
  });

  return (
    <Card title="Find businesses on OpenStreetMap">
      <Async state={options}>
        {(o) => {
          const catItems = o.categories.map((c) => ({ value: c.key, label: c.label, disabled: !c.osm_ready }));
          const locItems = o.locations.map((l) => ({ value: l.name, label: `${l.name}${l.emirate && l.emirate !== l.name ? ` (${l.emirate})` : ""}`, disabled: !l.map_ready }));
          const pre = o.preselected_categories;
          const selCats = cats ?? catItems.filter((c) => !c.disabled && (!pre || pre.includes(c.value))).map((c) => c.value);
          const selLocs = locs ?? locItems.filter((l) => !l.disabled).slice(0, 1).map((l) => l.value);
          const ready = catItems.some((c) => !c.disabled) && locItems.some((l) => !l.disabled);
          return (
            <div className="space-y-4">
              {!ready && <InlineError message="This client has no map filters or map areas yet. Add them under Settings → Targeting." />}
              {o.priority_brands?.length > 0 && (
                <p className="text-xs text-muted">Pre-selected: target customers of the high-priority brands ({o.priority_brands.join(", ")}). Change the selection freely.</p>
              )}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Field label="Business categories"><Checklist items={catItems} selected={selCats} onChange={setCats} disabledHint="No map filter configured for this category" /></Field>
                <Field label="Locations"><Checklist items={locItems} selected={selLocs} onChange={setLocs} disabledHint="No map area configured" /></Field>
              </div>
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Max results per location">
                  <input className="input w-32" type="number" min={1} max={500} value={limit} onChange={(e) => setLimit(e.target.value)} />
                </Field>
                <Button variant="secondary" busy={act.busy} disabled={running || !ready || !selCats.length || !selLocs.length}
                  onClick={() => { setCats(selCats); setLocs(selLocs); start(true); }}>Preview (saves nothing)</Button>
                <Button busy={act.busy} disabled={running || !ready || !selCats.length || !selLocs.length} icon="hunt"
                  onClick={() => { setCats(selCats); setLocs(selLocs); start(false); }}>Find & save</Button>
              </div>
              <InlineError message={act.error} />
              {running && <Progress label={job.progress || "Starting search…"} />}
              {job?.status === "failed" && <InlineError message={job.error} />}
              {job?.status === "done" && <HuntResult result={job.result} />}
              <p className="text-xs text-muted">Only the search (categories and map area) is sent to the public OpenStreetMap service. No customer data leaves this computer. {o.osm_attribution}</p>
            </div>
          );
        }}
      </Async>
    </Card>
  );
}

function HuntResult({ result }) {
  const { client } = useApp();
  const c = result.counts;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Badge tone="brand">{c.found} matching businesses</Badge>
        {!result.dry_run && <><Badge tone="brand">{c.created} new</Badge><Badge>{c.merged} merged</Badge></>}
        <Badge>{c.skipped} skipped (no name or off-target)</Badge>
        {c.error > 0 && <Badge tone="danger">{c.error} errors</Badge>}
      </div>
      {result.dry_run && result.preview.length > 0 && (
        <div className="max-h-80 overflow-auto rounded-lg border border-line">
          <Table>
            <thead className="sticky top-0 bg-surface2"><tr><th className="th">Name</th><th className="th">Category</th><th className="th">Area</th><th className="th">Phone</th><th className="th">Map</th></tr></thead>
            <tbody className="divide-y divide-line">
              {result.preview.map((p) => (
                <tr key={p.source_url}>
                  <td className="td text-strong">{p.name}</td>
                  <td className="td">{categoryLabel(client, p.category)}</td>
                  <td className="td">{p.area}</td>
                  <td className="td text-xs">{p.phones[0] || "—"}</td>
                  <td className="td"><a className="link text-xs" href={p.source_url} target="_blank" rel="noopener noreferrer">View</a></td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      {!result.dry_run && c.created > 0 && <Link to="/leads" className="link text-sm">Open the new leads →</Link>}
      <p className="text-xs text-muted">Map listings rarely include phone numbers. Use “Check websites” in Contact Intelligence to add published contacts.</p>
    </div>
  );
}

function WebsiteAnalyzer() {
  const { client, toast } = useApp();
  const [url, setUrl] = useState("");
  const [category, setCategory] = useState("");
  const [report, setReport] = useState(null);
  const [saved, setSaved] = useState(null);
  const act = useAction();
  const analyze = (save) => act.run(async () => {
    const r = await api("/api/discovery/website", { method: "POST", body: { url, save, category: category || null } });
    setReport(r.report);
    if (r.report.suggested_category && !category) setCategory(r.report.suggested_category);
    if (save) { setSaved(r.saved); toast(r.saved.status === "created" ? "Business saved" : r.saved.message || "Saved"); }
  });
  return (
    <Card title="Analyse a company website">
      <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); setSaved(null); analyze(false); }}>
        <input className="input" placeholder="https://company.example.com" value={url} onChange={(e) => setUrl(e.target.value)} required aria-label="Website URL" />
        <Button type="submit" busy={act.busy} variant="secondary">Analyse</Button>
      </form>
      <p className="mt-2 text-xs text-muted">Reads the homepage and up to 4 contact/about pages on the same site, respecting robots.txt. Personal emails are skipped. Nothing is saved until you click Save.</p>
      <div className="mt-3"><InlineError message={act.error} /></div>
      {report && (
        <div className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div><span className="label">Name</span><div className="text-strong">{report.name || "—"}</div></div>
            <div><span className="label">Location</span><div className="text-strong">{[report.area, report.emirate].filter(Boolean).join(", ") || "—"}</div></div>
            <div className="sm:col-span-2"><span className="label">Address</span><div className="text-strong">{report.address || "—"}</div></div>
            <div><span className="label">Brands</span><div className="text-ink">{report.brands.join(", ") || "—"}</div></div>
            <div><span className="label">Products</span><div className="text-ink">{report.product_keywords.join(", ") || "—"}</div></div>
          </div>
          <div>
            <span className="label">Published contacts</span>
            {report.contacts.length === 0 ? <p className="text-sm text-muted">None found.</p> : (
              <ul className="space-y-1 text-sm">
                {report.contacts.map((c) => <li key={c.contact_type + c.normalized}><Badge>{c.contact_type}</Badge> <span className="text-strong">{c.value}</span></li>)}
              </ul>
            )}
            {report.personal_emails_skipped > 0 && <p className="mt-1 text-xs text-muted">{report.personal_emails_skipped} personal email(s) were deliberately not collected.</p>}
          </div>
          <div className="text-xs text-muted">Pages read: {report.pages_fetched.length}{report.pages_skipped.length ? ` · skipped: ${report.pages_skipped.length}` : ""}</div>
          <div className="flex flex-col gap-2 border-t border-line pt-4 sm:flex-row sm:items-end">
            <Field label={`Category${report.suggested_category ? " (suggested)" : ""}`}>
              <Select value={category} onChange={setCategory} options={categoryOptions(client)} placeholder="Choose…" />
            </Field>
            <Button busy={act.busy} disabled={!category} onClick={() => analyze(true)}>Save to CRM</Button>
          </div>
          {report.category_evidence?.length > 0 && <p className="text-xs text-muted">Category evidence: {report.category_evidence.join(", ")}</p>}
          {saved?.business_id && <Link className="link text-sm" to={`/businesses/${saved.business_id}`}>Open “{saved.name}” →</Link>}
        </div>
      )}
    </Card>
  );
}

function RecentJobs() {
  const jobs = useApi(() => api("/api/discovery/jobs"), []);
  return (
    <Card title="Recent background jobs" actions={<Button size="sm" variant="ghost" icon="refresh" onClick={jobs.reload}>Refresh</Button>} bodyClass="p-0">
      <Async state={jobs} empty={(d) => d.length === 0} emptyTitle="No jobs since the server started">
        {(list) => (
          <ul className="divide-y divide-line">
            {list.map((j) => (
              <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="text-strong">{j.kind.replace("_", " ")}{j.params?.dry_run ? " (preview)" : ""}</span>
                <span className="text-xs text-muted">{timeAgo(j.started_at)}</span>
                <Badge tone={j.status === "done" ? "brand" : j.status === "failed" ? "danger" : "warn"}>{j.status}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </Card>
  );
}

export default function Hunter() {
  return (
    <>
      <PageHeader title="Business Hunter" subtitle="Find potential buyers from permitted public sources: OpenStreetMap and companies’ own websites." />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2"><OsmHunt /><WebsiteAnalyzer /></div>
        <div className="space-y-6">
          <RecentJobs />
          <Card title="Tip">
            <p className="text-sm text-ink">Map listings are great for finding businesses but rarely include contact details. Import your own lists under <Link className="link" to="/discovery">Business Discovery</Link>, then check official websites in <Link className="link" to="/contacts">Contact Intelligence</Link>.</p>
          </Card>
        </div>
      </div>
    </>
  );
}
