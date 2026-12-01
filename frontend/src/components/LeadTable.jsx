import { useState } from "react";
import BulkBar from "./BulkBar";
import { Link } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel, categoryOptions, EMIRATES } from "../lib/client-helpers";
import { fmtDate, LEAD_STATUSES } from "../lib/format";
import { useApi } from "../lib/hooks";
import {
  Async, BrandBadge, Button, Card, DemoBadge, Pagination, Select, StatusBadge, Table, TempBadge, WebsiteLink,
} from "./ui";

const SORTS = [
  { value: "score", label: "Score" }, { value: "created_at", label: "Date added" },
  { value: "updated_at", label: "Last updated" }, { value: "name", label: "Name" },
  { value: "next_followup_at", label: "Next follow-up" }, { value: "last_contact_at", label: "Last contact" },
];

export default function LeadTable({ fixedFilters = {}, initialSort = "created_at", title = "Leads" }) {
  const { client, toast } = useApp();
  const [filters, setFilters] = useState({ q: "", status: "", temperature: "", category: "", emirate: "", min_score: "", contact: "", followup: "", brand: "" });
  const [selected, setSelected] = useState([]);
  const [sort, setSort] = useState({ sort: initialSort, order: "desc" });
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);
  const query = { ...filters, ...fixedFilters, ...sort, page, page_size: 25 };
  const state = useApi(() => api("/api/businesses", { query }), [JSON.stringify(query)]);

  const set = (k) => (v) => { setFilters((f) => ({ ...f, [k]: v })); setPage(1); };
  const exportCsv = async () => {
    setExporting(true);
    try {
      const { page: _p, page_size: _s, ...q } = query;
      await download("/api/businesses/export.csv", "leads.csv", q);
      toast("CSV export downloaded");
    } catch (e) { toast(e.message, "error"); } finally { setExporting(false); }
  };
  const toggleSort = (key) => setSort((s) => ({ sort: key, order: s.sort === key && s.order === "desc" ? "asc" : "desc" }));
  const sortMark = (key) => (sort.sort === key ? (sort.order === "desc" ? " ↓" : " ↑") : "");

  return (
    <Card title={title} bodyClass="p-0" actions={
      <Button variant="secondary" size="sm" icon="download" busy={exporting} onClick={exportCsv}>Export CSV</Button>}>
      <div className="grid grid-cols-2 gap-2 border-b border-line p-4 lg:grid-cols-6">
        <input className="input col-span-2" placeholder="Search name, area, phone, email…" value={filters.q}
          onChange={(e) => set("q")(e.target.value)} aria-label="Search" />
        {!fixedFilters.status && <Select value={filters.status} onChange={set("status")} options={LEAD_STATUSES} placeholder="All statuses" aria-label="Status" />}
        {!fixedFilters.temperature && <Select value={filters.temperature} onChange={set("temperature")} options={["HOT", "WARM", "COLD"].map((t) => ({ value: t, label: t }))} placeholder="All temperatures" aria-label="Temperature" />}
        <Select value={filters.category} onChange={set("category")} options={categoryOptions(client)} placeholder="All categories" aria-label="Category" />
        <Select value={filters.emirate} onChange={set("emirate")} options={EMIRATES.map((e) => ({ value: e, label: e }))} placeholder="All emirates" aria-label="Emirate" />
        <Select value={`${sort.sort}:${sort.order}`} onChange={(v) => { const [s, o] = v.split(":"); setSort({ sort: s, order: o }); }}
          options={SORTS.flatMap((s) => [{ value: `${s.value}:desc`, label: `${s.label} ↓` }, { value: `${s.value}:asc`, label: `${s.label} ↑` }])} aria-label="Sort" />
        <input className="input" type="number" min={0} max={100} placeholder="Min score" value={filters.min_score}
          onChange={(e) => set("min_score")(e.target.value)} aria-label="Minimum score" />
        <Select value={filters.contact} onChange={set("contact")} placeholder="Any contact details" aria-label="Contact details"
          options={[{ value: "whatsapp", label: "Has WhatsApp" }, { value: "email", label: "Has email" }, { value: "phone", label: "Has phone" },
            { value: "any", label: "Has any contact" }, { value: "none", label: "No contact yet" }]} />
        {client?.brands?.length > 0 && (
          <Select value={filters.brand} onChange={set("brand")} placeholder="All brands" aria-label="Brand"
            options={client.brands.map((b) => ({ value: b.key, label: `${b.priority === "high" ? "★ " : ""}Fits ${b.name}` }))} />
        )}
        <Select value={filters.followup} onChange={set("followup")} placeholder="Any follow-up" aria-label="Follow-up"
          options={[{ value: "overdue", label: "Follow-up overdue" }, { value: "scheduled", label: "Follow-up scheduled" }, { value: "none", label: "No follow-up" }]} />
      </div>
      {selected.length > 0 && (
        <BulkBar leadIds={selected} onClear={() => setSelected([])} onDone={() => { setSelected([]); state.reload(); }} />
      )}
      <Async state={state} empty={(d) => d.total === 0} emptyTitle="No leads match"
        emptyMessage="Try other filters, or add businesses in Business Hunter or Business Discovery.">
        {(data) => (
          <>
            <Table>
              <thead className="bg-surface2/50">
                <tr>
                  <th className="th w-8">
                    <input type="checkbox" aria-label="Select all on this page"
                      checked={data.items.length > 0 && data.items.every((b) => selected.includes(b.lead?.id))}
                      onChange={(e) => {
                        const ids = data.items.map((b) => b.lead?.id).filter(Boolean);
                        setSelected(e.target.checked ? [...new Set([...selected, ...ids])] : selected.filter((x) => !ids.includes(x)));
                      }} />
                  </th>
                  <th className="th cursor-pointer" onClick={() => toggleSort("name")}>Business{sortMark("name")}</th>
                  <th className="th">Category</th>
                  {client?.brands?.length > 0 && <th className="th">Brand</th>}
                  <th className="th">Location</th>
                  <th className="th">Contacts</th>
                  <th className="th cursor-pointer" onClick={() => toggleSort("score")}>Score{sortMark("score")}</th>
                  <th className="th">Status</th>
                  <th className="th cursor-pointer" onClick={() => toggleSort("next_followup_at")}>Next follow-up{sortMark("next_followup_at")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((b) => (
                  <tr key={b.id} className="hover:bg-surface2/40">
                    <td className="td">
                      {b.lead && <input type="checkbox" aria-label={`Select ${b.name}`} checked={selected.includes(b.lead.id)}
                        onChange={(e) => setSelected(e.target.checked ? [...selected, b.lead.id] : selected.filter((x) => x !== b.lead.id))} />}
                    </td>
                    <td className="td">
                      <Link to={`/businesses/${b.id}`} className="font-medium text-strong hover:text-brand">{b.name}</Link>
                      {b.is_demo && <span className="ml-2 align-middle"><DemoBadge /></span>}
                      {b.website && <div className="mt-0.5"><WebsiteLink url={b.website} /></div>}
                    </td>
                    <td className="td text-ink">{categoryLabel(client, b.category)}</td>
                    {client?.brands?.length > 0 && <td className="td">{b.best_brand
                      ? <BrandBadge name={b.best_brand} priority={client.brands.find((x) => x.name === b.best_brand)?.priority} />
                      : <span className="text-xs text-muted">—</span>}</td>}
                    <td className="td text-ink">{[b.area, b.emirate].filter(Boolean).join(", ") || "—"}</td>
                    <td className="td whitespace-nowrap text-xs text-ink">
                      {b.primary_whatsapp && <div>WA {b.primary_whatsapp}</div>}
                      {b.primary_phone && <div>☎ {b.primary_phone}</div>}
                      {b.primary_email && <div className="max-w-[180px] truncate">{b.primary_email}</div>}
                      {!b.primary_whatsapp && !b.primary_phone && !b.primary_email && <span className="text-muted">None</span>}
                    </td>
                    <td className="td whitespace-nowrap">
                      <span className="mr-2 font-semibold text-strong">{b.lead?.score ?? "—"}</span>
                      <TempBadge value={b.lead?.temperature} />
                    </td>
                    <td className="td"><StatusBadge value={b.lead?.status} /></td>
                    <td className="td whitespace-nowrap text-ink">{fmtDate(b.lead?.next_followup_at)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </Async>
    </Card>
  );
}
