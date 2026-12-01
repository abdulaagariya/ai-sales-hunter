import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useApp } from "../lib/app-state";
import { Icon } from "./icons";

export const NAV = [
  { to: "/", label: "Dashboard Overview", icon: "dashboard", end: true },
  { to: "/hunter", label: "Business Hunter", icon: "hunt" },
  { to: "/discovery", label: "Business Discovery", icon: "upload" },
  { to: "/contacts", label: "Contact Intelligence", icon: "contact" },
  { to: "/leads", label: "Lead Management", icon: "leads" },
  { to: "/hot-leads", label: "Hot Leads", icon: "fire" },
  { to: "/profiles", label: "Business Profiles", icon: "building" },
  { to: "/agents", label: "AI Sales Agents", icon: "agent" },
  { to: "/outreach", label: "WhatsApp Outreach", icon: "whatsapp" },
  { to: "/templates", label: "Message Templates", icon: "template" },
  { to: "/followups", label: "Follow-up Manager", icon: "calendar" },
  { to: "/analytics", label: "Sales Analytics", icon: "chart" },
  { to: "/products", label: "Product Catalog", icon: "template" },
  { to: "/sources", label: "Data Sources", icon: "source" },
  { to: "/logs", label: "System Logs", icon: "logs" },
  { to: "/settings", label: "Settings", icon: "settings" },
];

function Brand({ client }) {
  return (
    <div className="flex items-center gap-3 px-4 py-5">
      {client?.has_logo ? (
        <img src={`/api/clients/${client.id}/logo`} alt={`${client.name} logo`} className="h-11 w-11 shrink-0 rounded-lg object-contain" />
      ) : (
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-brand/15 text-sm font-bold text-brand" aria-hidden="true">
          {(client?.name || "AI").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}
        </div>
      )}
      <div className="min-w-0">
        <div className="break-words text-sm font-semibold uppercase leading-snug tracking-wider text-ink" data-testid="client-name">{client?.name || "AI Sales Hunter"}</div>
        <div className="mt-0.5 text-xs text-muted">{client?.tagline || "AI Sales Hunter"}</div>
      </div>
    </div>
  );
}

function Sidebar({ client, onNavigate }) {
  return (
    <nav className="flex h-full flex-col" aria-label="Main">
      <Brand client={client} />
      <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-4">
        {NAV.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} onClick={onNavigate}
            className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${
              isActive ? "bg-brand/10 font-medium text-brand" : "text-ink hover:bg-surface2 hover:text-strong"}`}>
            <Icon name={item.icon} /> {item.label}
          </NavLink>
        ))}
      </div>
      <div className="border-t border-line px-4 py-3 text-[11px] leading-relaxed text-muted">
        Local AI · data stays on this PC
      </div>
    </nav>
  );
}

function Toasts() {
  const { toasts } = useApp();
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`pointer-events-auto rounded-lg border px-4 py-3 text-sm shadow-card ${
          t.kind === "error" ? "border-danger/40 bg-surface text-danger" : "border-brand/40 bg-surface text-strong"}`}>
          {t.message}
        </div>
      ))}
    </div>
  );
}

export default function Layout() {
  const { client, clients, selectClient, user, logout } = useApp();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  const active = clients.filter((c) => c.is_active);
  const [demo, setDemo] = useState(0);
  useEffect(() => {
    let stop = false;
    api("/api/demo").then((d) => !stop && setDemo(d.demo_businesses)).catch(() => {});
    return () => { stop = true; };
  }, [client?.id, location.pathname]);

  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-line bg-surface lg:block">
        <Sidebar client={client} />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setOpen(false)}>
          <div className="absolute inset-0 bg-black/70" />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-line bg-surface" onClick={(e) => e.stopPropagation()}>
            <Sidebar client={client} onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-bg/90 px-4 py-3 backdrop-blur sm:px-6">
        <button className="text-ink lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Icon name="menu" className="h-5 w-5" /></button>
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <label htmlFor="client-switch" className="hidden text-xs uppercase tracking-wide text-muted sm:block">Client</label>
          <select id="client-switch" className="input max-w-[16rem] py-1.5" value={client?.id || ""}
            onChange={(e) => selectClient(e.target.value)}>
            {active.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <span className="hidden text-sm text-muted sm:inline">{user?.username}</span>
        <button className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm text-ink hover:bg-surface2" onClick={logout}>
          <Icon name="logout" /> <span className="hidden sm:inline">Sign out</span>
        </button>
      </header>
      {demo > 0 && (
        <div className="border-b border-warm/40 bg-warm/10 px-4 py-2 text-center text-sm text-warm sm:px-6" role="status">
          This client contains <strong>{demo} DEMO businesses</strong> (fictional, marked “Demo”, never contactable).{" "}
          <NavLink to="/settings?tab=backups" className="underline">Delete demo data before real use</NavLink>
        </div>
      )}
      <main className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6">
        {/* key forces pages to reload their data when the active client changes */}
        <Outlet key={client?.id} />
      </main>
      <Toasts />
    </div>
  );
}
