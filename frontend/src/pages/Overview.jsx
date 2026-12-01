import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel } from "../lib/client-helpers";
import { AGENTS, fmtNumber, humanize, timeAgo } from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import { DailyBars, Donut, HBar } from "../components/charts";
import {
  Async, Badge, BrandBadge, Button, Card, DemoBadge, EmptyState, InlineError, PageHeader, StatCard, StatusBadge, TempBadge, WebsiteLink,
} from "../components/ui";

export default function Overview() {
  const { client, toast } = useApp();
  const backup = useAction();
  const stats = useApi(() => api("/api/stats"), []);
  const hot = useApi(() => api("/api/businesses", { query: { sort: "score", order: "desc", page_size: 6, min_score: 40 } }), []);
  const logs = useApi(() => api("/api/logs/agents", { query: { page_size: 8 } }), []);

  return (
    <>
      <PageHeader title="Dashboard Overview"
        subtitle={`Live figures from the ${client?.name || ""} database. Demo records, if loaded, are marked DEMO.`}
        actions={<>
          <Button variant="secondary" size="sm" icon="download" busy={backup.busy} onClick={() => backup.run(async () => {
            const b = await api("/api/backups", { method: "POST", client: false });
            toast(`Backup saved: ${b.filename}`);
          })}>Backup now</Button>
          <Button variant="secondary" size="sm" icon="refresh" onClick={() => { stats.reload(); hot.reload(); logs.reload(); }}>Refresh</Button>
        </>} />
      <InlineError message={backup.error} />
      <Async state={stats} empty={(s) => s.businesses_total === 0} emptyTitle="No businesses yet"
        emptyMessage="Start by finding businesses on the map, importing a CSV list, or analysing a company website."
        emptyAction={<div className="flex flex-wrap justify-center gap-2">
          <Link to="/hunter"><Button icon="hunt">Open Business Hunter</Button></Link>
          <Link to="/discovery"><Button variant="secondary" icon="upload">Import CSV</Button></Link></div>}>
        {(s) => {
          const temps = [
            { name: "HOT", value: s.leads_by_temperature.HOT, color: "hot" },
            { name: "WARM", value: s.leads_by_temperature.WARM, color: "warm" },
            { name: "COLD", value: s.leads_by_temperature.COLD, color: "cold" },
          ];
          const scored = temps.reduce((a, t) => a + t.value, 0);
          const categories = Object.entries(s.businesses_by_category)
            .map(([k, v]) => ({ name: categoryLabel(client, k), value: v }))
            .sort((a, b) => b.value - a.value).slice(0, 8);
          const trend = s.businesses_added_by_day.map((d) => ({
            ...d, label: new Date(`${d.date}T00:00:00`).toLocaleDateString(undefined, { day: "2-digit", month: "short" }) }));
          const contactable = (s.contacts_by_type.phone || 0) + (s.contacts_by_type.whatsapp || 0) + (s.contacts_by_type.email || 0);
          return (
            <div className="space-y-6">
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <StatCard label="Businesses" value={fmtNumber(s.businesses_total)} hint={`+${s.businesses_added_7d} in the last 7 days`} />
                <StatCard label="Hot leads" value={fmtNumber(s.leads_by_temperature.HOT)} chip={<TempBadge value="HOT" />}
                  hint={`${fmtNumber(s.leads_by_temperature.WARM)} warm · ${fmtNumber(s.leads_unscored)} unscored`} />
                <StatCard label="Qualified" value={fmtNumber(s.leads_by_status.QUALIFIED)} chip={<StatusBadge value="QUALIFIED" />}
                  hint={s.average_score !== null ? `Average score ${s.average_score}` : "No leads scored yet"} />
                <Link to="/followups" className="block rounded-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-brand/50">
                  <StatCard label="Follow-ups scheduled" value={fmtNumber(s.followups_pending)}
                    chip={s.followups_overdue ? <Badge tone="warn">{s.followups_overdue} overdue</Badge> : undefined}
                    hint={s.followups_overdue ? `${s.followups_overdue} overdue · open manager` : "None overdue · open manager"} />
                </Link>
              </div>
              <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
                <Card title="Lead temperature">
                  {scored ? (
                    <>
                      <Donut data={temps} />
                      <div className="mt-2 flex justify-center gap-4 text-xs">
                        {temps.map((t) => <span key={t.name} className="flex items-center gap-1"><TempBadge value={t.name} /> {t.value}</span>)}
                      </div>
                    </>
                  ) : <EmptyState title="No scored leads" message="Run the Lead Qualifier from AI Sales Agents." />}
                </Card>
                <Card title="Businesses added (last 30 days)" className="xl:col-span-2"><DailyBars data={trend} /></Card>
              </div>
              {s.leads_by_brand?.length > 0 && (
                <Card title="Leads by brand" actions={<Link to="/leads" className="link text-xs">Filter leads by brand</Link>}>
                  <ul className="space-y-3">
                    {s.leads_by_brand.map((b) => {
                      const max = Math.max(1, ...s.leads_by_brand.map((x) => x.fits));
                      return (
                        <li key={b.key}>
                          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                            <BrandBadge name={b.name} priority={b.priority} />
                            <span className="text-xs text-muted"><span className="font-semibold text-strong">{b.fits}</span> leads fit · <span className="font-semibold text-strong">{b.recommended}</span> recommended</span>
                          </div>
                          <div className="mt-1.5 h-2 rounded-full bg-surface2">
                            <div className="relative h-2 rounded-full bg-brand/40" style={{ width: `${(b.fits / max) * 100}%` }}>
                              <div className="absolute inset-y-0 left-0 rounded-full bg-brand" style={{ width: b.fits ? `${(b.recommended / b.fits) * 100}%` : 0 }} />
                            </div>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                  <p className="mt-3 text-xs text-muted">Dark bar: leads where this brand is recommended. Light bar: all leads it clearly fits. ★ = high-priority brand. Updated when leads are scored.</p>
                </Card>
              )}
              <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                <Card title="Top categories"><HBar data={categories} /></Card>
                <Card title="Pipeline by status" bodyClass="p-4">
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                    {Object.entries(s.leads_by_status).map(([k, v]) => (
                      <Link key={k} to={`/leads?status=${k}`} className="rounded-lg border border-line bg-surface2/40 px-3 py-2 hover:border-brand/50">
                        <div className="text-[11px] uppercase tracking-wide text-muted">{humanize(k)}</div>
                        <div className="text-lg font-semibold text-strong">{fmtNumber(v)}</div>
                      </Link>
                    ))}
                  </div>
                  <div className="mt-4 flex flex-wrap gap-2 text-xs text-muted">
                    <Badge>{fmtNumber(contactable)} contacts</Badge>
                    <Badge>{fmtNumber(s.verified_businesses)} verified businesses</Badge>
                    <Badge>{fmtNumber(s.suppressed_contacts)} suppressed</Badge>
                    <Badge>{fmtNumber(s.products_total)} products</Badge>
                  </div>
                </Card>
              </div>
            </div>
          );
        }}
      </Async>
      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card title="Best leads" actions={<Link to="/hot-leads" className="link text-sm">View all</Link>} bodyClass="p-0">
          <Async state={hot} empty={(d) => d.items.length === 0} emptyTitle="No warm or hot leads yet"
            emptyMessage="Leads scoring 40 or more appear here.">
            {(d) => (
              <ul className="divide-y divide-line">
                {d.items.map((b) => (
                  <li key={b.id} className="flex items-center justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <Link to={`/businesses/${b.id}`} className="block truncate text-sm font-medium text-strong hover:text-brand">{b.name}</Link>
                      {b.is_demo && <DemoBadge />}
                      <div className="truncate text-xs text-muted">{categoryLabel(client, b.category)} · {[b.area, b.emirate].filter(Boolean).join(", ")}</div>
                      <WebsiteLink url={b.website} className="mt-0.5" />
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="text-sm font-semibold text-strong">{b.lead?.score}</span>
                      <TempBadge value={b.lead?.temperature} />
                      <StatusBadge value={b.lead?.status} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
        <Card title="Recent agent activity" actions={<Link to="/logs" className="link text-sm">All logs</Link>} bodyClass="p-0">
          <Async state={logs} empty={(d) => d.items.length === 0} emptyTitle="No activity yet">
            {(d) => (
              <ul className="divide-y divide-line">
                {d.items.map((l) => (
                  <li key={l.id} className="px-4 py-3">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className={l.level === "info" ? "text-brand" : l.level === "warning" ? "text-warm" : "text-danger"}>{AGENTS[l.agent] || l.agent}</span>
                      <span className="text-muted">{timeAgo(l.created_at)}</span>
                    </div>
                    <div className="mt-0.5 text-sm text-ink">{l.message}</div>
                  </li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
      </div>
    </>
  );
}
