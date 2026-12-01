import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { AGENTS, timeAgo } from "../lib/format";
import { useAction, useApi, useJob } from "../lib/hooks";
import {
  Async, Badge, Button, Card, InlineError, PageHeader, Progress, Select,
} from "../components/ui";

const AGENT_INFO = [
  { key: "business_hunter", desc: "Finds businesses on OpenStreetMap, company websites and your CSV lists.", link: "/hunter" },
  { key: "contact_intelligence", desc: "Collects and confirms published contacts from official websites.", link: "/contacts" },
  { key: "business_analyst", desc: "Writes fact-checked summaries of each business with the local AI.", action: "analyze" },
  { key: "lead_qualifier", desc: "Scores every lead 0–100 with a full explanation (rule-based).", action: "score" },
  { key: "proposal_writer", desc: "Writes personalised proposals in English, Arabic and Hindi from your templates or the local AI, checked for invented claims.", link: "/outreach" },
  { key: "whatsapp_outreach", desc: "Checks consent, opens WhatsApp click-to-chat links, tracks sending and replies. You press Send.", link: "/outreach" },
  { key: "followup_manager", desc: "Schedules follow-ups and stops them after refusal or opt-out.", link: "/followups" },
];

function AiStatus() {
  const status = useApi(() => api("/api/system/ai/status", { client: false }), []);
  const [lang, setLang] = useState("en");
  const [test, setTest] = useState(null);
  const act = useAction();
  return (
    <Card title="Local AI engine" actions={<Button size="sm" variant="ghost" icon="refresh" onClick={status.reload}>Refresh</Button>}>
      <Async state={status}>
        {(s) => (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={s.reachable ? "brand" : "danger"}>{s.reachable ? `Ollama ${s.version} running` : "Ollama not running"}</Badge>
              {s.active_model && <Badge tone={s.fallback_used ? "warn" : "brand"}>Model: {s.active_model}</Badge>}
              {s.loaded_models.map((m) => <Badge key={m.name}>{m.name} in memory · {m.gpu_percent}% on GPU</Badge>)}
            </div>
            {s.message && <p className="text-warm">{s.message}</p>}
            <div className="flex flex-wrap items-end gap-2 border-t border-line pt-3">
              <Select className="w-36" value={lang} onChange={setLang} options={[{ value: "en", label: "English" }, { value: "ar", label: "Arabic" }, { value: "hi", label: "Hindi" }]} aria-label="Test language" />
              <Button size="sm" variant="secondary" busy={act.busy} disabled={!s.reachable}
                onClick={() => act.run(async () => setTest(await api("/api/system/ai/test", { method: "POST", body: { language: lang }, client: false })))}>Test AI</Button>
              <Link to="/settings?tab=ai" className="link text-xs">Change model</Link>
            </div>
            <InlineError message={act.error} />
            {test && (
              <div className="rounded-lg border border-line bg-surface2/40 p-3">
                <p dir={lang === "ar" ? "rtl" : "ltr"} className="text-strong">{test.text}</p>
                <p className="mt-2 text-xs text-muted">{test.model} · {(test.duration_ms / 1000).toFixed(1)} s · {test.language_ok ? "language check passed" : "language check failed"}</p>
              </div>
            )}
          </div>
        )}
      </Async>
    </Card>
  );
}

function BatchActions() {
  const { toast } = useApp();
  const [jobId, setJobId] = useState(null);
  const [minScore, setMinScore] = useState(40);
  const [limit, setLimit] = useState(10);
  const act = useAction();
  const job = useJob(jobId, (j) => toast(j.status === "done"
    ? `Analysed ${j.result.counts.analyzed} leads (${j.result.counts.needs_review} need review)` : j.error, j.status === "done" ? "success" : "error"));
  const running = job && ["queued", "running"].includes(job.status);
  return (
    <Card title="Run agents">
      <div className="space-y-5 text-sm">
        <div>
          <div className="mb-2 font-medium text-strong">Lead Qualifier</div>
          <Button busy={act.busy} onClick={() => act.run(async () => {
            const r = await api("/api/intelligence/score-all", { method: "POST", body: {} });
            toast(`Scored ${r.scored}: ${r.HOT} hot, ${r.WARM} warm, ${r.COLD} cold · ${r.qualified} newly qualified`);
          })}>Score all leads</Button>
        </div>
        <div className="border-t border-line pt-4">
          <div className="mb-2 font-medium text-strong">Business Analyst</div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs text-muted">Min score<input className="input mt-1 w-24" type="number" min={0} max={100} value={minScore} onChange={(e) => setMinScore(e.target.value)} /></label>
            <label className="text-xs text-muted">How many<input className="input mt-1 w-24" type="number" min={1} max={100} value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
            <Button variant="secondary" busy={act.busy} disabled={running} icon="sparkle"
              onClick={() => act.run(async () => setJobId((await api("/api/intelligence/analyze", { method: "POST", body: { min_score: Number(minScore), limit: Number(limit) } })).id))}>Analyse best leads</Button>
          </div>
          <p className="mt-2 text-xs text-muted">About 30–40 seconds per business on this PC. Runs in the background.</p>
          {running && <div className="mt-2"><Progress label={job.progress || "Starting…"} /></div>}
          {job?.status === "failed" && <InlineError message={job.error} />}
        </div>
        <InlineError message={act.error} />
      </div>
    </Card>
  );
}

export default function Agents() {
  const logs = useApi(() => api("/api/logs/agents", { query: { page_size: 200 } }), []);
  const last = {};
  (logs.data?.items || []).forEach((l) => { if (!last[l.agent]) last[l.agent] = l; });
  return (
    <>
      <PageHeader title="AI Sales Agents" subtitle="Seven specialised agents. All AI runs locally; every action is logged." />
      <div className="mb-6 grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {AGENT_INFO.map((a) => {
          const l = last[a.key];
          return (
            <div key={a.key} className="card flex flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="font-medium text-strong">{AGENTS[a.key]}</div>
                <Badge tone="brand">Active</Badge>
              </div>
              <p className="mt-2 flex-1 text-sm text-ink">{a.desc}</p>
              <div className="mt-3 border-t border-line pt-3 text-xs text-muted">
                {l ? <>Last: {l.message.slice(0, 90)}{l.message.length > 90 ? "…" : ""} · {timeAgo(l.created_at)}</> : "No activity yet"}
              </div>
              {a.link && <Link to={a.link} className="link mt-2 text-xs">Open →</Link>}
            </div>
          );
        })}
      </div>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2"><AiStatus /><BatchActions /></div>
    </>
  );
}
