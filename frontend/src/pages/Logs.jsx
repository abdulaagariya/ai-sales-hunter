import { useState } from "react";
import { api } from "../lib/api";
import { AGENTS, fmtDate, humanize } from "../lib/format";
import { useApi } from "../lib/hooks";
import { Async, Badge, Card, PageHeader, Pagination, Select, Table, Tabs } from "../components/ui";

function AgentLogs() {
  const [agent, setAgent] = useState("");
  const [level, setLevel] = useState("");
  const [page, setPage] = useState(1);
  const q = { agent, level, page, page_size: 50 };
  const state = useApi(() => api("/api/logs/agents", { query: q }), [JSON.stringify(q)]);
  return (
    <Card bodyClass="p-0">
      <div className="grid grid-cols-1 gap-2 border-b border-line p-4 sm:grid-cols-2 lg:w-1/2">
        <Select value={agent} onChange={(v) => { setAgent(v); setPage(1); }} placeholder="All agents"
          options={Object.entries(AGENTS).map(([k, v]) => ({ value: k, label: v }))} aria-label="Agent" />
        <Select value={level} onChange={(v) => { setLevel(v); setPage(1); }} placeholder="All levels" options={["info", "warning", "error"]} aria-label="Level" />
      </div>
      <Async state={state} empty={(d) => d.total === 0} emptyTitle="No log entries">
        {(d) => (
          <>
            <Table>
              <thead><tr><th className="th">Time</th><th className="th">Agent</th><th className="th">Level</th><th className="th">Message</th></tr></thead>
              <tbody className="divide-y divide-line">
                {d.items.map((l) => (
                  <tr key={l.id}>
                    <td className="td whitespace-nowrap text-xs text-muted">{fmtDate(l.created_at, true)}</td>
                    <td className="td whitespace-nowrap">{AGENTS[l.agent] || l.agent}</td>
                    <td className="td"><Badge tone={l.level === "error" ? "danger" : l.level === "warning" ? "warn" : "neutral"}>{l.level}</Badge></td>
                    <td className="td text-ink">{l.message}
                      {l.details && <details className="mt-1"><summary className="cursor-pointer text-xs text-muted">Details</summary>
                        <pre className="mt-1 max-w-2xl overflow-auto whitespace-pre-wrap text-[11px] text-muted">{JSON.stringify(l.details, null, 2)}</pre></details>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        )}
      </Async>
    </Card>
  );
}

function AuditLogs() {
  const [page, setPage] = useState(1);
  const state = useApi(() => api("/api/logs/audit", { query: { page, page_size: 50 } }), [page]);
  return (
    <Card bodyClass="p-0">
      <Async state={state} empty={(d) => d.total === 0} emptyTitle="No audit entries">
        {(d) => (
          <>
            <Table>
              <thead><tr><th className="th">Time</th><th className="th">User</th><th className="th">Action</th><th className="th">Record</th><th className="th">IP</th></tr></thead>
              <tbody className="divide-y divide-line">
                {d.items.map((a) => (
                  <tr key={a.id}>
                    <td className="td whitespace-nowrap text-xs text-muted">{fmtDate(a.created_at, true)}</td>
                    <td className="td">{a.username || "—"}</td>
                    <td className="td"><Badge tone={a.action.includes("fail") ? "danger" : "neutral"}>{humanize(a.action)}</Badge></td>
                    <td className="td text-ink">{a.entity ? `${a.entity}${a.entity_id ? ` #${a.entity_id}` : ""}` : "—"}</td>
                    <td className="td text-xs text-muted">{a.ip_address || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        )}
      </Async>
    </Card>
  );
}

export default function Logs() {
  const [tab, setTab] = useState("agents");
  return (
    <>
      <PageHeader title="System Logs" subtitle="What each agent did, and who did what (audit trail)." />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "agents", label: "Agent activity" }, { value: "audit", label: "Audit trail" }]} />
      {tab === "agents" ? <AgentLogs /> : <AuditLogs />}
    </>
  );
}
