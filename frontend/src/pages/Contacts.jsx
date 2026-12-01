import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { fmtNumber } from "../lib/format";
import { useAction, useApi, useJob } from "../lib/hooks";
import {
  Async, Badge, Button, Card, EmptyState, Field, InlineError, PageHeader, Progress, StatCard, Table,
} from "../components/ui";

export default function Contacts() {
  const { toast } = useApp();
  const stats = useApi(() => api("/api/stats"), []);
  const [report, setReport] = useState(null);
  const [limit, setLimit] = useState(20);
  const [force, setForce] = useState(false);
  const [jobId, setJobId] = useState(null);
  const act = useAction();
  const job = useJob(jobId, (j) => {
    if (j.status === "done") {
      toast(`Checked ${j.result.targets} websites: +${j.result.counts.contacts_added} contacts`);
      stats.reload();
    } else toast(j.error, "error");
  });
  const running = job && ["queued", "running"].includes(job.status);
  return (
    <>
      <PageHeader title="Contact Intelligence"
        subtitle="Published business contacts only: each confirmed on the business’s own website, with the page and date recorded. Nothing is guessed." />
      <Async state={stats}>
        {(s) => (
          <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard label="Phones" value={fmtNumber(s.contacts_by_type.phone)} />
            <StatCard label="Published WhatsApp" value={fmtNumber(s.contacts_by_type.whatsapp)} />
            <StatCard label="Business emails" value={fmtNumber(s.contacts_by_type.email)} />
            <StatCard label="Suppressed" value={fmtNumber(s.suppressed_contacts)} hint="Never contacted" />
          </div>
        )}
      </Async>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card title="Check official websites">
          <p className="mb-4 text-sm text-ink">For businesses with a website on record, read their homepage and contact pages (robots.txt respected), then add or confirm the contacts they publish. Leads are re-scored automatically.</p>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="How many businesses"><input className="input w-28" type="number" min={1} max={200} value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
            <label className="mb-2 flex items-center gap-2 text-sm text-ink"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Re-check already checked sites</label>
            <Button icon="hunt" busy={act.busy} disabled={running}
              onClick={() => act.run(async () => setJobId((await api("/api/intelligence/enrich", { method: "POST", body: { limit: Number(limit), force } })).id))}>Start</Button>
          </div>
          <div className="mt-3 space-y-3">
            <InlineError message={act.error} />
            {running && <Progress label={job.progress || "Starting…"} />}
            {job?.status === "failed" && <InlineError message={job.error} />}
            {job?.status === "done" && (job.result.targets === 0
              ? <EmptyState title="Nothing to check" message="No unchecked businesses with a website. Tick “Re-check” to refresh." />
              : (
                <div className="max-h-80 overflow-auto rounded-lg border border-line">
                  <Table>
                    <thead className="sticky top-0 bg-surface2"><tr><th className="th">Business</th><th className="th">Result</th></tr></thead>
                    <tbody className="divide-y divide-line">
                      {job.result.results.map((r) => (
                        <tr key={r.business_id}>
                          <td className="td"><Link className="link" to={`/businesses/${r.business_id}`}>{r.name}</Link></td>
                          <td className="td text-xs">{r.status === "enriched"
                            ? <span className="text-brand">+{r.contacts_added} new, {r.contacts_confirmed} confirmed · score {r.score} {r.temperature}</span>
                            : <span className="text-warm">{r.message}</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </div>
              ))}
          </div>
        </Card>
        <Card title="Validate stored contacts" actions={
          <Button size="sm" variant="secondary" busy={act.busy} onClick={() => act.run(async () => setReport(await api("/api/intelligence/validate-contacts", { method: "POST" })))}>Run check</Button>}>
          {!report ? <EmptyState title="Not run yet" message="Re-checks every phone and email format, and lists invalid or suppressed contacts. Nothing is deleted." /> : (
            <div className="space-y-3 text-sm">
              <div className="flex flex-wrap gap-2">
                <Badge tone="brand">{report.valid} valid</Badge>
                <Badge tone={report.invalid.length ? "danger" : "neutral"}>{report.invalid.length} invalid</Badge>
                <Badge tone={report.suppressed.length ? "warn" : "neutral"}>{report.suppressed.length} suppressed</Badge>
                <Badge>{report.unverified} not yet confirmed</Badge>
              </div>
              <p className="text-xs text-muted">{report.note}</p>
              {[...report.invalid.map((x) => ({ ...x, kind: "Invalid" })), ...report.suppressed.map((x) => ({ ...x, kind: "Suppressed" }))].slice(0, 50).map((x) => (
                <div key={`${x.kind}${x.business_id}${x.value}`} className="flex justify-between gap-2 border-t border-line pt-2">
                  <Link className="link" to={`/businesses/${x.business_id}`}>{x.business}</Link>
                  <span className="text-xs text-ink">{x.kind}: {x.value}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
