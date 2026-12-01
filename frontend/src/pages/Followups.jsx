import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { fmtDate, isoToLocalInput, localInputToIso, toDate } from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import { Async, Badge, Button, Card, InlineError, PageHeader, Table, Tabs } from "../components/ui";

/** End of the viewer's local day, as the naive-UTC ISO string the API expects. */
function endOfTodayIso() {
  const d = new Date();
  d.setHours(23, 59, 59, 0);
  return d.toISOString().slice(0, 19);
}

const TABS = [
  { value: "due", label: "Due now" }, { value: "upcoming", label: "Upcoming" },
  { value: "done", label: "Done" }, { value: "cancelled", label: "Cancelled" }, { value: "all", label: "All" },
];

function queryFor(tab) {
  if (tab === "due") return { status: "pending", due_before: endOfTodayIso() };
  if (tab === "upcoming") return { status: "pending", due_after: endOfTodayIso() };
  if (tab === "all") return {};
  return { status: tab };
}

export default function Followups() {
  const { toast, client } = useApp();
  const navigate = useNavigate();
  const [tab, setTab] = useState("due");
  const state = useApi(() => api("/api/followups", { query: { ...queryFor(tab), limit: 500 } }), [tab]);
  const [editing, setEditing] = useState({});
  const act = useAction();
  const update = (f, body, msg) => act.run(async () => {
    await api(`/api/followups/${f.id}`, { method: "PATCH", body });
    toast(msg);
    setEditing((e) => ({ ...e, [f.id]: undefined }));
    state.reload();
  });
  const prepare = (f) => act.run(async () => {
    const d = await api(`/api/followups/${f.id}/draft`, { method: "POST" });
    toast(`${d.purpose === "permission_request" ? "Permission reminder" : "Follow-up"} draft ready (${d.channel})`);
    navigate(`/outreach/${f.business_id}`);
  });
  const now = Date.now();
  const m = client.messaging;
  return (
    <>
      <PageHeader title="Follow-up Manager"
        subtitle={`Follow-ups are scheduled ${m.followup_interval_days} days after each message you send (max ${m.max_followups} per lead). Replies, refusals and opt-outs cancel them automatically.`} />
      <Tabs value={tab} onChange={setTab} tabs={TABS} />
      <InlineError message={act.error} />
      <Card bodyClass="p-0">
        <Async state={state} empty={(d) => d.length === 0}
          emptyTitle={tab === "due" ? "Nothing due today" : `No ${tab === "all" ? "" : tab} follow-ups`}
          emptyMessage="Follow-ups are created when you confirm a sent message, or from a business profile.">
          {(list) => (
            <Table>
              <thead><tr><th className="th">Due</th><th className="th">Business</th><th className="th">Note</th><th className="th">Status</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-line">
                {list.map((f) => {
                  const overdue = f.status === "pending" && toDate(f.due_at)?.getTime() < now;
                  return (
                    <tr key={f.id}>
                      <td className={`td whitespace-nowrap ${overdue ? "font-medium text-warm" : "text-strong"}`}>
                        {editing[f.id] !== undefined ? (
                          <input type="datetime-local" className="input py-1" value={editing[f.id]}
                            onChange={(e) => setEditing({ ...editing, [f.id]: e.target.value })} aria-label="New due date" />
                        ) : <>{fmtDate(f.due_at, true)}{overdue && <span className="ml-2 text-xs">overdue</span>}</>}
                      </td>
                      <td className="td"><Link className="link" to={`/businesses/${f.business_id}`}>{f.business_name}</Link></td>
                      <td className="td text-ink">{f.note || "—"}{f.cancel_reason && <div className="text-xs text-muted">{f.cancel_reason}</div>}
                        {f.draft_id && <div className="text-xs text-brand">Draft prepared</div>}</td>
                      <td className="td"><Badge tone={f.status === "pending" ? "warn" : f.status === "done" ? "brand" : "neutral"}>{f.status}</Badge></td>
                      <td className="td whitespace-nowrap text-right">
                        {f.status === "pending" && (editing[f.id] !== undefined ? (
                          <>
                            <Button size="sm" busy={act.busy} onClick={() => update(f, { due_at: localInputToIso(editing[f.id]) }, "Rescheduled")}>Save</Button>
                            <Button size="sm" variant="ghost" onClick={() => setEditing({ ...editing, [f.id]: undefined })}>Cancel</Button>
                          </>
                        ) : (
                          <>
                            {f.draft_id
                              ? <Link to={`/outreach/${f.business_id}`}><Button size="sm" icon="whatsapp">Open draft</Button></Link>
                              : <Button size="sm" icon="whatsapp" busy={act.busy} onClick={() => prepare(f)}>Prepare message</Button>}
                            <Button size="sm" variant="secondary" onClick={() => update(f, { status: "done" }, "Marked done")}>Done</Button>
                            <Button size="sm" variant="ghost" onClick={() => setEditing({ ...editing, [f.id]: isoToLocalInput(f.due_at) })}>Reschedule</Button>
                            <Button size="sm" variant="ghost" onClick={() => update(f, { status: "cancelled" }, "Cancelled")}>Cancel</Button>
                          </>
                        ))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
        </Async>
      </Card>
    </>
  );
}
