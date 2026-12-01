import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel } from "../lib/client-helpers";
import { fmtAED, fmtNumber, humanize } from "../lib/format";
import { useApi } from "../lib/hooks";
import { DailyBars, HBar, VBar } from "../components/charts";
import { Async, Card, EmptyState, PageHeader, StatCard } from "../components/ui";

const FUNNEL = ["NEW", "VERIFIED", "QUALIFIED", "DRAFT_READY", "SENT", "REPLIED", "INTERESTED"];
const STAGES = ["prospecting", "proposal", "negotiation", "won", "lost"];

export default function Analytics() {
  const { client } = useApp();
  const stats = useApi(() => api("/api/stats"), []);
  return (
    <>
      <PageHeader title="Sales Analytics" subtitle="Pipeline, lead quality and data coverage for this client, from live data." />
      <Async state={stats} empty={(s) => s.businesses_total === 0} emptyTitle="No data to analyse yet"
        emptyMessage="Analytics appear once businesses are added.">
        {(s) => {
          const funnel = FUNNEL.map((k) => ({ name: humanize(k), value: s.leads_by_status[k] || 0 }));
          const emirates = Object.entries(s.businesses_by_emirate).map(([k, v]) => ({ name: k === "unknown" ? "Unknown" : k, value: v }))
            .sort((a, b) => b.value - a.value);
          const cats = Object.entries(s.businesses_by_category).map(([k, v]) => ({ name: categoryLabel(client, k), value: v }))
            .sort((a, b) => b.value - a.value);
          const trend = s.businesses_added_by_day.map((d) => ({ ...d,
            label: new Date(`${d.date}T00:00:00`).toLocaleDateString(undefined, { day: "2-digit", month: "short" }) }));
          const opps = STAGES.map((k) => ({ name: humanize(k), value: s.opportunities_by_stage[k] || 0, aed: s.opportunity_value_aed_by_stage[k] || 0 }));
          const openValue = opps.filter((o) => !["Won", "Lost"].includes(o.name)).reduce((a, o) => a + o.aed, 0);
          const scored = s.score_histogram.reduce((a, b) => a + b.count, 0);
          const contacted = ["SENT", "REPLIED", "INTERESTED", "NOT_INTERESTED"].reduce((a, k) => a + (s.leads_by_status[k] || 0), 0);
          const replied = ["REPLIED", "INTERESTED", "NOT_INTERESTED"].reduce((a, k) => a + (s.leads_by_status[k] || 0), 0);
          return (
            <div className="space-y-6">
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <StatCard label="Average lead score" value={s.average_score ?? "—"} hint={`${fmtNumber(scored)} scored leads`} />
                <StatCard label="Contacted" value={fmtNumber(contacted)} hint={contacted ? `${Math.round((replied / contacted) * 100)}% replied` : "No messages sent yet"} />
                <StatCard label="Open pipeline" value={fmtAED(openValue)} hint="Sum of your own estimates" />
                <StatCard label="Won deals" value={fmtNumber(s.opportunities_by_stage.won || 0)} hint={fmtAED(s.opportunity_value_aed_by_stage.won || 0)} />
              </div>
              <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                <Card title="Sales funnel (current status)"><HBar data={funnel} /></Card>
                <Card title="Lead score distribution">
                  {scored ? <VBar data={s.score_histogram} xKey="range" dataKey="count" name="Leads" /> :
                    <EmptyState title="No scored leads" message="Score leads from AI Sales Agents." />}
                </Card>
                <Card title="Businesses by category"><HBar data={cats} height={Math.max(220, cats.length * 28)} /></Card>
                <Card title="Businesses by emirate"><HBar data={emirates} /></Card>
                <Card title="Opportunities by stage">
                  {opps.some((o) => o.value) ? <VBar data={opps} name="Opportunities" /> :
                    <EmptyState title="No opportunities yet" message="Add opportunities on a business profile when a lead shows interest." />}
                </Card>
                <Card title="New businesses per day (30 days)"><DailyBars data={trend} /></Card>
              </div>
            </div>
          );
        }}
      </Async>
    </>
  );
}
