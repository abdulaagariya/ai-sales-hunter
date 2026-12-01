import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { fmtAED, fmtDate, fmtNumber, humanize } from "../lib/format";
import { useAction, useApi, useJob } from "../lib/hooks";
import { HBar } from "../components/charts";
import {
  Async, Badge, Button, Card, EmptyState, InlineError, PageHeader, Pagination, Progress, Select,
  StatCard, Table,
} from "../components/ui";

const AVAIL_TONE = { in_stock: "brand", out_of_stock: "danger", on_backorder: "warn", not_listed: "neutral" };

export function Availability({ value }) {
  if (!value) return <span className="text-xs text-muted">Unknown</span>;
  return <Badge tone={AVAIL_TONE[value]}>{humanize(value)}</Badge>;
}

export function Price({ p }) {
  if (p.price_aed === null || p.price_aed === undefined) {
    return <span className="text-xs text-muted">{p.price_note || "—"}</span>;
  }
  return (
    <span className="whitespace-nowrap">
      <span className="font-semibold text-strong">{fmtAED(p.price_aed)}</span>
      {p.regular_price_aed && <span className="ml-2 text-xs text-muted line-through">{fmtAED(p.regular_price_aed)}</span>}
      {p.price_note && <span className="block text-[11px] text-muted">{p.price_note}</span>}
    </span>
  );
}

function SyncCard({ summary, onDone }) {
  const { toast, client } = useApp();
  const [jobId, setJobId] = useState(null);
  const act = useAction();
  const job = useJob(jobId, (j) => {
    if (j.status === "done") {
      const c = j.result.counts;
      toast(`Synced ${j.result.products} products: ${c.created} new, ${c.updated} updated, ${c.not_listed} no longer listed`);
      onDone();
    } else toast(`Sync failed: ${j.error}`, "error");
  });
  const running = job && ["queued", "running"].includes(job.status);
  const cat = client.catalog;
  const csvAct = useAction();
  const importCsv = (file) => csvAct.run(async () => {
    const form = new FormData();
    form.append("file", file);
    const r = await api("/api/products/import-csv", { method: "POST", form });
    toast(`Catalog CSV: ${r.counts.created} new, ${r.counts.updated} updated, ${r.counts.error} errors`);
    onDone();
  });
  const brandsAct = useAction();
  return (
    <Card title="Catalog source">
      <div className="space-y-3 text-sm">
        {cat.type === "woocommerce" && (
          <>
            <p className="text-ink">Read-only sync from the public WooCommerce store <a className="link" href={cat.url} target="_blank" rel="noopener noreferrer">{cat.url}</a>. Only public product pages are read; nothing on the website is changed and no passwords are used.</p>
            <div className="flex flex-wrap items-center gap-2">
              <Button icon="refresh" busy={act.busy} disabled={running}
                onClick={() => act.run(async () => setJobId((await api("/api/products/sync", { method: "POST" })).id))}>Sync now</Button>
              <span className="text-xs text-muted">Last sync: {summary.last_synced_at ? fmtDate(summary.last_synced_at, true) : "never"}</span>
            </div>
            {running && <Progress label={job.progress || "Starting…"} />}
            {job?.status === "failed" && <InlineError message={job.error} />}
          </>
        )}
        {cat.type === "csv" && (
          <>
            <p className="text-ink">Upload a CSV with columns such as <code className="text-strong">name, model, brand, category, price_aed, product_url, availability</code>.</p>
            <input type="file" accept=".csv" aria-label="Catalog CSV"
              className="text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-surface2 file:px-3 file:py-2 file:text-strong"
              onChange={(e) => e.target.files?.[0] && importCsv(e.target.files[0])} />
            <InlineError message={csvAct.error} />
          </>
        )}
        {cat.type === "none" && (
          <EmptyState title="No catalog source" message="Choose WooCommerce or CSV under Settings → Product catalog."
            action={<Link to="/settings?tab=catalog"><Button variant="secondary">Open settings</Button></Link>} />
        )}
        <InlineError message={act.error} />
        {summary.listed > 0 && (
          <div className="border-t border-line pt-3">
            <Button size="sm" variant="secondary" busy={brandsAct.busy} onClick={() => brandsAct.run(async () => {
              const r = await api("/api/products/brands-to-scoring", { method: "POST" });
              toast(r.added.length ? `Added to lead scoring: ${r.added.join(", ")}` : "All catalog brands are already in the scoring rules");
            })}>Use catalog brands in lead scoring</Button>
            <p className="mt-1 text-xs text-muted">Leads that mention these brands score higher. Re-score leads afterwards.</p>
            <InlineError message={brandsAct.error} />
          </div>
        )}
      </div>
    </Card>
  );
}

export default function Products() {
  const summary = useApi(() => api("/api/products/summary"), []);
  const [f, setF] = useState({ q: "", brand: "", category: "", availability: "" });
  const [sort, setSort] = useState("name:asc");
  const [page, setPage] = useState(1);
  const [s, o] = sort.split(":");
  const query = { ...f, sort: s, order: o, page, page_size: 25 };
  const list = useApi(() => api("/api/products", { query }), [JSON.stringify(query)]);
  const set = (k) => (v) => { setF({ ...f, [k]: v }); setPage(1); };
  const reload = () => { summary.reload(); list.reload(); };
  return (
    <>
      <PageHeader title="Product Catalog" subtitle="Your own product range, used to match businesses with products to offer. Prices and stock are shown as published on your store." />
      <Async state={summary}>
        {(sm) => (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Products listed" value={fmtNumber(sm.listed)} hint={sm.total > sm.listed ? `${sm.total - sm.listed} no longer listed` : undefined} />
              <StatCard label="In stock" value={fmtNumber(sm.availability.in_stock || 0)} chip={<Badge tone="brand">In stock</Badge>} />
              <StatCard label="Brands" value={fmtNumber(sm.brands.length)} hint={sm.brands.slice(0, 3).map((b) => b.name).join(", ")} />
              <StatCard label="Categories" value={fmtNumber(sm.categories.length)} />
            </div>
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
              <SyncCard summary={sm} onDone={reload} />
              <Card title="Top brands" className="xl:col-span-2">
                {sm.brands.length ? <HBar data={sm.brands.slice(0, 10).map((b) => ({ name: b.name, value: b.count }))} height={Math.max(180, Math.min(10, sm.brands.length) * 28)} />
                  : <EmptyState title="No products yet" message="Sync or import your catalog." />}
              </Card>
            </div>
            <Card bodyClass="p-0">
              <div className="grid grid-cols-1 gap-2 border-b border-line p-4 sm:grid-cols-2 lg:grid-cols-5">
                <input className="input lg:col-span-2" placeholder="Search name, model, brand…" value={f.q} onChange={(e) => set("q")(e.target.value)} aria-label="Search products" />
                <Select value={f.brand} onChange={set("brand")} placeholder="All brands" options={sm.brands.map((b) => ({ value: b.name, label: `${b.name} (${b.count})` }))} aria-label="Brand" />
                <Select value={f.category} onChange={set("category")} placeholder="All categories" options={sm.categories.map((c) => ({ value: c.name, label: `${c.name} (${c.count})` }))} aria-label="Category" />
                <Select value={f.availability} onChange={set("availability")} placeholder="Listed products" aria-label="Availability"
                  options={["in_stock", "out_of_stock", "on_backorder", "not_listed"]} />
                <Select value={sort} onChange={(v) => { setSort(v); setPage(1); }} aria-label="Sort"
                  options={[{ value: "name:asc", label: "Name A–Z" }, { value: "price:asc", label: "Price ↑" }, { value: "price:desc", label: "Price ↓" }, { value: "brand:asc", label: "Brand" }]} />
              </div>
              <Async state={list} empty={(d) => d.total === 0} emptyTitle="No products match">
                {(d) => (
                  <>
                    <Table>
                      <thead><tr><th className="th">Product</th><th className="th">Brand</th><th className="th">Category</th><th className="th">Price</th><th className="th">Availability</th></tr></thead>
                      <tbody className="divide-y divide-line">
                        {d.items.map((p) => (
                          <tr key={p.id}>
                            <td className="td">
                              <div className="flex items-center gap-3">
                                {p.image_url ? <img src={p.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-10 w-10 shrink-0 rounded bg-white object-contain" />
                                  : <div className="h-10 w-10 shrink-0 rounded bg-surface2" />}
                                <div className="min-w-0">
                                  {p.product_url ? <a className="line-clamp-2 font-medium text-strong hover:text-brand" title={p.name} href={p.product_url} target="_blank" rel="noopener noreferrer">{p.name}</a>
                                    : <span className="font-medium text-strong">{p.name}</span>}
                                  {(p.model || p.sku) && <div className="text-xs text-muted">{[p.model && `Model ${p.model}`, p.sku && `SKU ${p.sku}`].filter(Boolean).join(" · ")}</div>}
                                </div>
                              </div>
                            </td>
                            <td className="td">{p.brand || "—"}</td>
                            <td className="td text-ink">{p.category || "—"}</td>
                            <td className="td"><Price p={p} /></td>
                            <td className="td"><Availability value={p.availability} /></td>
                          </tr>
                        ))}
                      </tbody>
                    </Table>
                    <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
                  </>
                )}
              </Async>
            </Card>
          </div>
        )}
      </Async>
    </>
  );
}
