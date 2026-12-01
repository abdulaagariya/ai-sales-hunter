import { useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { LEAD_STATUSES, localInputToIso } from "../lib/format";
import { useAction } from "../lib/hooks";
import { Button, InlineError, Select } from "./ui";

/** Bulk actions for selected leads. Opted-out and not-interested leads are skipped by the API. */
export default function BulkBar({ leadIds, onDone, onClear }) {
  const { toast } = useApp();
  const [action, setAction] = useState("set_status");
  const [status, setStatus] = useState("RESEARCHING");
  const [due, setDue] = useState("");
  const act = useAction();
  const run = () => act.run(async () => {
    const body = { lead_ids: leadIds, action };
    if (action === "set_status") body.status = status;
    if (action === "schedule_followup") body.due_at = localInputToIso(due);
    const r = await api("/api/leads/bulk", { method: "POST", body });
    toast(`${r.updated} updated${r.skipped ? `, ${r.skipped} skipped (opted out, not interested or unchanged)` : ""}`);
    onDone();
  });
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-brand/5 px-4 py-3 text-sm">
      <span className="font-medium text-strong">{leadIds.length} selected</span>
      <Select className="w-48 py-1.5" value={action} onChange={setAction} aria-label="Bulk action"
        options={[{ value: "set_status", label: "Set status" }, { value: "schedule_followup", label: "Schedule follow-up" }, { value: "score", label: "Re-score" }]} />
      {action === "set_status" && (
        <Select className="w-52 py-1.5" value={status} onChange={setStatus} aria-label="New status"
          options={LEAD_STATUSES.filter((s) => s !== "OPTED_OUT")} />
      )}
      {action === "schedule_followup" && (
        <input type="datetime-local" className="input w-56 py-1.5" value={due} onChange={(e) => setDue(e.target.value)} aria-label="Follow-up date" />
      )}
      <Button size="sm" busy={act.busy} disabled={action === "schedule_followup" && !due} onClick={run}>Apply</Button>
      <Button size="sm" variant="ghost" onClick={onClear}>Clear selection</Button>
      <span className="text-xs text-muted">Opt-outs are recorded one business at a time, on its profile.</span>
      <div className="w-full"><InlineError message={act.error} /></div>
    </div>
  );
}
