import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { categoryLabel, categoryOptions } from "../lib/client-helpers";
import { useApi } from "../lib/hooks";
import { Async, DemoBadge, PageHeader, Pagination, Select, StatusBadge, TempBadge } from "../components/ui";

export default function Profiles() {
  const { client } = useApp();
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const query = { q, category, page, page_size: 24, sort: "score", order: "desc" };
  const state = useApi(() => api("/api/businesses", { query }), [JSON.stringify(query)]);
  return (
    <>
      <PageHeader title="Business Profiles" subtitle="Every business with its key facts. Open a profile for contacts, consent, the score explanation and the AI analysis." />
      <div className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-[1fr_260px]">
        <input className="input" placeholder="Search businesses…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Search" />
        <Select value={category} onChange={(v) => { setCategory(v); setPage(1); }} options={categoryOptions(client)} placeholder="All categories" aria-label="Category" />
      </div>
      <Async state={state} empty={(d) => d.total === 0} emptyTitle="No business profiles"
        emptyMessage="Profiles are created when you find or import businesses.">
        {(d) => (
          <div className="card overflow-hidden">
            <div className="grid grid-cols-1 gap-px bg-line sm:grid-cols-2 xl:grid-cols-3">
              {d.items.map((b) => (
                <Link key={b.id} to={`/businesses/${b.id}`} className="block bg-surface p-4 transition hover:bg-surface2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate font-medium text-strong">{b.name}</div>
                      {b.is_demo && <DemoBadge />}
                      <div className="truncate text-xs text-muted">{categoryLabel(client, b.category)}</div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {b.lead?.score !== null && b.lead?.score !== undefined && <span className="text-sm font-semibold text-strong">{b.lead.score}</span>}
                      <TempBadge value={b.lead?.temperature} />
                    </div>
                  </div>
                  <div className="mt-3 space-y-1 text-xs text-ink">
                    <div>{[b.area, b.emirate].filter(Boolean).join(", ") || "Location unknown"}</div>
                    <div className="truncate">{b.primary_whatsapp || b.primary_phone || b.primary_email || "No published contact"}</div>
                  </div>
                  <div className="mt-3 flex items-center justify-between">
                    <StatusBadge value={b.lead?.status} />
                    {b.verified_at && <span className="text-[11px] text-brand">Verified</span>}
                  </div>
                </Link>
              ))}
            </div>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </div>
        )}
      </Async>
    </>
  );
}
