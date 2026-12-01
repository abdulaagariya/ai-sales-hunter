import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryOptions, EMIRATES } from "../lib/client-helpers";
import { useAction } from "../lib/hooks";
import {
  Badge, Button, Card, Field, InlineError, PageHeader, Select, Table,
} from "../components/ui";

function CsvImport() {
  const { toast } = useApp();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [onDup, setOnDup] = useState("skip");
  const act = useAction();
  const send = (path, extra = {}) => {
    const form = new FormData();
    form.append("file", file);
    Object.entries(extra).forEach(([k, v]) => form.append(k, v));
    return api(path, { method: "POST", form });
  };
  const doPreview = () => act.run(async () => { setResult(null); setPreview(await send("/api/discovery/csv/preview")); });
  const doImport = () => act.run(async () => {
    const r = await send("/api/discovery/csv/import", { on_duplicate: onDup });
    setResult(r);
    setPreview(null);
    toast(`Imported: ${r.counts.created} new, ${r.counts.merged} merged`);
  });
  const rows = (result || preview)?.rows || [];
  const counts = (result || preview)?.counts;
  return (
    <Card title="Import a CSV list" actions={
      <Button size="sm" variant="secondary" icon="download" onClick={() => download("/api/discovery/csv/template", "template.csv").catch((e) => toast(e.message, "error"))}>Template</Button>}>
      <div className="space-y-4">
        <p className="text-sm text-ink">Columns such as <code className="text-strong">name, category, phone, whatsapp, email, website, area, emirate, source_url</code> are recognised automatically. Check the preview before importing.</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <input type="file" accept=".csv,text/csv" aria-label="CSV file"
            className="block w-full text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-surface2 file:px-3 file:py-2 file:text-strong"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); setResult(null); }} />
          <Button variant="secondary" disabled={!file} busy={act.busy} onClick={doPreview}>Preview</Button>
        </div>
        <InlineError message={act.error} />
        {counts && (
          <div className="flex flex-wrap gap-2">
            {Object.entries(counts).map(([k, v]) => <Badge key={k} tone={k === "error" && v ? "danger" : k === "new" || k === "created" ? "brand" : "neutral"}>{v} {k}</Badge>)}
          </div>
        )}
        {(result || preview)?.notes?.map((n) => <p key={n} className="text-xs text-warm">{n}</p>)}
        {rows.length > 0 && (
          <div className="max-h-96 overflow-auto rounded-lg border border-line">
            <Table>
              <thead className="sticky top-0 bg-surface2"><tr><th className="th">Row</th><th className="th">Business</th><th className="th">Result</th><th className="th">Notes</th></tr></thead>
              <tbody className="divide-y divide-line">
                {rows.map((r) => (
                  <tr key={r.row}>
                    <td className="td text-muted">{r.row}</td>
                    <td className="td text-strong">{r.business_id ? <Link className="link" to={`/businesses/${r.business_id}`}>{r.name}</Link> : r.name || "—"}</td>
                    <td className="td"><Badge tone={r.status === "error" ? "danger" : r.status === "new" || r.status === "created" ? "brand" : "neutral"}>{r.status}</Badge></td>
                    <td className="td text-xs text-ink">{r.messages.join(" · ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
        {preview && (
          <div className="flex flex-col gap-2 border-t border-line pt-4 sm:flex-row sm:items-end">
            <Field label="Existing businesses">
              <Select value={onDup} onChange={setOnDup} options={[{ value: "skip", label: "Skip duplicates" }, { value: "merge", label: "Merge new contacts into them" }]} />
            </Field>
            <Button busy={act.busy} onClick={doImport} disabled={!preview.counts.new && onDup === "skip"}>Import</Button>
          </div>
        )}
      </div>
    </Card>
  );
}

function ManualAdd() {
  const { client, toast } = useApp();
  const navigate = useNavigate();
  const empty = { name: "", category: "", website: "", area: "", emirate: "", source_url: "", phone: "", whatsapp: "", email: "" };
  const [f, setF] = useState(empty);
  const act = useAction();
  const [dup, setDup] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  const submit = (e) => {
    e.preventDefault();
    setDup(null);
    act.run(async () => {
      const contacts = ["phone", "whatsapp", "email"].filter((t) => f[t]).map((t) => ({ contact_type: t, value: f[t] }));
      try {
        const b = await api("/api/businesses", { method: "POST", body: {
          name: f.name, category: f.category, website: f.website || null, area: f.area || null,
          emirate: f.emirate || null, source_url: f.source_url || null, contacts } });
        toast("Business added");
        navigate(`/businesses/${b.id}`);
      } catch (err) {
        if (err.status === 409 && err.detail?.existing_id) { setDup(err.detail); return; }
        throw err;
      }
    });
  };
  return (
    <Card title="Add a business manually">
      <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Business name"><input className="input" value={f.name} onChange={set("name")} required minLength={2} /></Field>
        <Field label="Category"><Select value={f.category} onChange={set("category")} options={categoryOptions(client)} placeholder="Choose…" required /></Field>
        <Field label="Website"><input className="input" value={f.website} onChange={set("website")} placeholder="https://" /></Field>
        <Field label="Where you found it (URL)"><input className="input" value={f.source_url} onChange={set("source_url")} placeholder="https://" /></Field>
        <Field label="Area"><input className="input" value={f.area} onChange={set("area")} placeholder="e.g. Deira" /></Field>
        <Field label="Emirate"><Select value={f.emirate} onChange={set("emirate")} options={EMIRATES.map((e) => ({ value: e, label: e }))} placeholder="—" /></Field>
        <Field label="Public business phone"><input className="input" value={f.phone} onChange={set("phone")} placeholder="04 123 4567" /></Field>
        <Field label="Published WhatsApp"><input className="input" value={f.whatsapp} onChange={set("whatsapp")} placeholder="+971 50 123 4567" /></Field>
        <Field label="General business email"><input className="input" type="email" value={f.email} onChange={set("email")} placeholder="sales@company.example.com" /></Field>
        <div className="flex items-end"><Button type="submit" busy={act.busy} className="w-full">Add business</Button></div>
        <div className="sm:col-span-2"><InlineError message={act.error} />
          {dup && <div className="rounded-lg border border-warm/40 bg-warm/10 px-3 py-2 text-sm text-warm">
            {dup.message}. <Link className="underline" to={`/businesses/${dup.existing_id}`}>Open “{dup.existing_name}”</Link></div>}
        </div>
        <p className="text-xs text-muted sm:col-span-2">Only enter publicly published business details. Never invent contact details.</p>
      </form>
    </Card>
  );
}

export default function Discovery() {
  return (
    <>
      <PageHeader title="Business Discovery" subtitle="Bring in businesses from your own lists, with validation and duplicate detection." />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2"><CsvImport /><ManualAdd /></div>
    </>
  );
}
