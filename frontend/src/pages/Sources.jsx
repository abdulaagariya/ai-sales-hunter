import { useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { fmtDate, humanize } from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import { Async, Badge, Button, Card, ConfirmButton, Field, InlineError, PageHeader, Select, Table } from "../components/ui";

export default function Sources() {
  const { toast } = useApp();
  const sources = useApi(() => api("/api/sources"), []);
  const suppression = useApi(() => api("/api/suppression"), []);
  const [form, setForm] = useState({ name: "", source_type: "manual", url: "", terms_notes: "" });
  const [supp, setSupp] = useState({ channel: "all", value: "", reason: "" });
  const act = useAction();

  const addSource = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api("/api/sources", { method: "POST", body: { ...form, url: form.url || null, terms_notes: form.terms_notes || null } });
      setForm({ name: "", source_type: "manual", url: "", terms_notes: "" });
      toast("Source added");
      sources.reload();
    });
  };
  const toggle = (s) => act.run(async () => {
    await api(`/api/sources/${s.id}`, { method: "PATCH", body: { is_active: !s.is_active } });
    sources.reload();
  });
  const addSupp = (e) => {
    e.preventDefault();
    act.run(async () => {
      await api("/api/suppression", { method: "POST", body: { ...supp, reason: supp.reason || null } });
      setSupp({ channel: "all", value: "", reason: "" });
      toast("Added to suppression list");
      suppression.reload();
    });
  };
  return (
    <>
      <PageHeader title="Data Sources" subtitle="Where every business came from, and the do-not-contact list. Only permitted public sources and your own lists are used." />
      <InlineError message={act.error} />
      <div className="space-y-6">
        <Card title="Research sources" bodyClass="p-0">
          <Async state={sources} empty={(d) => d.length === 0} emptyTitle="No sources yet" emptyMessage="Sources are recorded automatically when you hunt, import or analyse websites.">
            {(list) => (
              <Table>
                <thead><tr><th className="th">Source</th><th className="th">Type</th><th className="th">Businesses added</th><th className="th">Last used</th><th className="th">Terms / licence</th><th className="th">Active</th></tr></thead>
                <tbody className="divide-y divide-line">
                  {list.map((s) => (
                    <tr key={s.id}>
                      <td className="td"><div className="font-medium text-strong">{s.name}</div>
                        {s.url && <a className="link text-xs" href={s.url} target="_blank" rel="noopener noreferrer">{s.url.replace(/^https?:\/\//, "")}</a>}</td>
                      <td className="td">{humanize(s.source_type)}</td>
                      <td className="td">{s.records_found}</td>
                      <td className="td whitespace-nowrap">{fmtDate(s.last_run_at, true)}</td>
                      <td className="td max-w-xs text-xs text-ink">{s.terms_notes || "—"}{s.robots_allowed && <div className="text-brand">robots.txt allowed</div>}</td>
                      <td className="td"><button onClick={() => toggle(s)} aria-label={s.is_active ? "Deactivate" : "Activate"}>
                        <Badge tone={s.is_active ? "brand" : "neutral"}>{s.is_active ? "Active" : "Inactive"}</Badge></button></td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Async>
          <form onSubmit={addSource} className="grid grid-cols-1 gap-2 border-t border-line p-4 md:grid-cols-[1fr_180px_1fr_1fr_auto]">
            <input className="input" placeholder="Source name (e.g. Trade fair visitor list)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required minLength={2} aria-label="Source name" />
            <Select value={form.source_type} onChange={(v) => setForm({ ...form, source_type: v })} options={["manual", "public_directory", "company_website", "csv_import"]} aria-label="Source type" />
            <input className="input" placeholder="URL (optional)" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} aria-label="Source URL" />
            <input className="input" placeholder="Terms / permission notes" value={form.terms_notes} onChange={(e) => setForm({ ...form, terms_notes: e.target.value })} aria-label="Terms notes" />
            <Button type="submit" variant="secondary" busy={act.busy}>Add</Button>
          </form>
        </Card>
        <Card title="Suppression list (do not contact)" bodyClass="p-0">
          <Async state={suppression} empty={(d) => d.length === 0} emptyTitle="Nobody on the list" emptyMessage="Opt-outs are added automatically. You can also add numbers or emails yourself.">
            {(list) => (
              <Table>
                <thead><tr><th className="th">Contact</th><th className="th">Channel</th><th className="th">Reason</th><th className="th">Added</th><th className="th" /></tr></thead>
                <tbody className="divide-y divide-line">
                  {list.map((s) => (
                    <tr key={s.id}>
                      <td className="td font-medium text-strong">{s.value}</td>
                      <td className="td">{s.channel}</td>
                      <td className="td text-ink">{s.reason || "—"}</td>
                      <td className="td whitespace-nowrap text-xs">{fmtDate(s.created_at, true)} · {s.created_by || "system"}</td>
                      <td className="td text-right"><ConfirmButton confirmLabel="Remove" onConfirm={() => act.run(async () => {
                        await api(`/api/suppression/${s.id}`, { method: "DELETE" }); suppression.reload(); })}>Remove</ConfirmButton></td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Async>
          <form onSubmit={addSupp} className="grid grid-cols-1 gap-2 border-t border-line p-4 md:grid-cols-[140px_1fr_1fr_auto]">
            <Select value={supp.channel} onChange={(v) => setSupp({ ...supp, channel: v })} options={["all", "whatsapp", "phone", "email"]} aria-label="Channel" />
            <input className="input" placeholder="Phone number or email" value={supp.value} onChange={(e) => setSupp({ ...supp, value: e.target.value })} required aria-label="Contact" />
            <input className="input" placeholder="Reason" value={supp.reason} onChange={(e) => setSupp({ ...supp, reason: e.target.value })} aria-label="Reason" />
            <Button type="submit" variant="secondary" busy={act.busy}>Suppress</Button>
          </form>
        </Card>
        <Field label="Note"><p className="text-xs text-muted">Removing an entry does not restore consent. Record fresh consent on the business profile before contacting them again.</p></Field>
      </div>
    </>
  );
}
