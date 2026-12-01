import { Children, cloneElement, isValidElement, useEffect, useId, useState } from "react";
import { Icon } from "./icons";
import { humanize } from "../lib/format";

const cx = (...c) => c.filter(Boolean).join(" ");

export function Button({ variant = "primary", size = "md", busy, icon, className, children, ...props }) {
  const base = "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition " +
    "focus:outline-none focus-visible:ring-2 focus-visible:ring-brand/50 disabled:cursor-not-allowed disabled:opacity-50";
  const sizes = { sm: "px-2.5 py-1.5 text-xs", md: "px-3.5 py-2 text-sm" };
  const variants = {
    primary: "bg-brand text-black hover:brightness-110",
    secondary: "border border-line bg-surface2 text-strong hover:border-brand/60",
    ghost: "text-ink hover:bg-surface2 hover:text-strong",
    danger: "border border-danger/40 bg-danger/10 text-danger hover:bg-danger/20",
  };
  return (
    <button className={cx(base, sizes[size], variants[variant], className)} disabled={busy || props.disabled} {...props}>
      {busy ? <Spinner /> : icon ? <Icon name={icon} /> : null}
      {children}
    </button>
  );
}

export function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg className={cx("animate-spin", className)} viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" fill="none" opacity="0.25" />
      <path d="M22 12a10 10 0 00-10-10" stroke="currentColor" strokeWidth="3" fill="none" />
    </svg>
  );
}

export function Card({ title, actions, children, className, bodyClass = "p-4" }) {
  return (
    <section className={cx("card", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          {title && <h2 className="text-xs font-semibold uppercase tracking-wider text-ink">{title}</h2>}
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-ink/80">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** KPI tile: numbers are always white; colour is reserved for status chips. */
export function StatCard({ label, value, hint, chip }) {
  return (
    <div className="card h-full p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs font-medium uppercase tracking-wide text-ink">{label}</div>
        {chip}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums text-strong">{value}</div>
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
    </div>
  );
}

/** Clickable website link (new tab) with a globe icon. */
export function WebsiteLink({ url, className }) {
  if (!url) return null;
  const label = url.replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/$/, "");
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
      className={cx("inline-flex max-w-full items-center gap-1 text-xs font-medium text-brand hover:underline", className)}
      title={`Open ${label} in a new tab`}>
      <Icon name="globe" className="h-3.5 w-3.5 shrink-0" />
      <span className="truncate">{label}</span>
    </a>
  );
}

const tempStyles = { HOT: "bg-hot/15 text-hot border-hot/30", WARM: "bg-warm/15 text-warm border-warm/30",
  COLD: "bg-cold/15 text-cold border-cold/30" };

export function Badge({ children, tone = "neutral", className }) {
  const tones = {
    neutral: "border-line bg-surface2 text-ink",
    brand: "border-brand/30 bg-brand/10 text-brand",
    danger: "border-danger/30 bg-danger/10 text-danger",
    warn: "border-warm/30 bg-warm/10 text-warm",
  };
  return (
    <span className={cx("inline-flex items-center whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium",
      tones[tone] || tones.neutral, className)}>{children}</span>
  );
}

/** Small brand chip; high-priority brands get a star. */
export function BrandBadge({ name, priority }) {
  if (!name) return null;
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-brand/30 bg-brand/10 px-2 py-0.5 text-xs font-medium text-brand"
      title={priority === "high" ? `${name} (high-priority brand)` : name}>
      {priority === "high" && <span aria-label="high priority">★</span>}{name}
    </span>
  );
}

export function DemoBadge({ show = true }) {
  if (!show) return null;
  return <span className="inline-flex items-center rounded border border-warm/50 bg-warm/10 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-warm" title="Fictional demo data">Demo</span>;
}

export function TempBadge({ value }) {
  if (!value) return <Badge>Unscored</Badge>;
  return <span className={cx("inline-flex rounded-full border px-2 py-0.5 text-xs font-semibold", tempStyles[value])}>{value}</span>;
}

const statusTone = { QUALIFIED: "brand", INTERESTED: "brand", REPLIED: "brand", VERIFIED: "brand",
  NOT_INTERESTED: "danger", OPTED_OUT: "danger", PERMISSION_PENDING: "warn" };
export function StatusBadge({ value }) {
  return <Badge tone={statusTone[value] || "neutral"}>{humanize(value)}</Badge>;
}

export function Loading({ label = "Loading…" }) {
  return (
    <div className="flex items-center justify-center gap-3 py-12 text-sm text-muted" role="status">
      <Spinner /> {label}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-danger/30 bg-danger/5 px-4 py-10 text-center" role="alert">
      <div className="text-sm font-medium text-danger">Something went wrong</div>
      <div className="max-w-xl text-sm text-ink">{error?.message || String(error)}</div>
      {onRetry && <Button variant="secondary" size="sm" icon="refresh" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function EmptyState({ title, message, action }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-12 text-center">
      <div className="text-sm font-medium text-strong">{title}</div>
      {message && <div className="max-w-md text-sm text-muted">{message}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Renders loading / error / empty / content for a useApi() result. */
export function Async({ state, empty, emptyTitle = "Nothing here yet", emptyMessage, emptyAction, children }) {
  if (state.loading && !state.data) return <Loading />;
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (empty && empty(state.data)) return <EmptyState title={emptyTitle} message={emptyMessage} action={emptyAction} />;
  return children(state.data);
}

/** Label + control + hint. The label is linked to the control (accessible name = label only). */
export function Field({ label, hint, error, children }) {
  const autoId = useId();
  const only = Children.count(children) === 1 && isValidElement(children) ? children : null;
  const id = only?.props.id || autoId;
  const hintId = `${id}-hint`;
  // Plain inputs and our <Select> forward id/aria props to the real form control.
  const linkable = only && (typeof only.type === "string" || only.type === Select);
  const control = linkable
    ? cloneElement(only, { id, "aria-describedby": hint || error ? hintId : undefined })
    : children;
  return (
    <div className="block">
      {label && (linkable
        ? <label htmlFor={id} className="label">{label}</label>
        : <span className="label">{label}</span>)}
      {control}
      {hint && !error && <span id={hintId} className="mt-1 block text-xs text-muted">{hint}</span>}
      {error && <span id={hintId} className="mt-1 block text-xs text-danger">{error}</span>}
    </div>
  );
}

export function Select({ value, onChange, options, placeholder, className, ...props }) {
  return (
    <select className={cx("input", className)} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...props}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => {
        const opt = typeof o === "string" ? { value: o, label: humanize(o) } : o;
        return <option key={opt.value} value={opt.value}>{opt.label}</option>;
      })}
    </select>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="mb-4 flex flex-wrap gap-1 border-b border-line" role="tablist">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value}
          className={cx("-mb-px border-b-2 px-3 py-2 text-sm transition",
            value === t.value ? "border-brand text-strong" : "border-transparent text-muted hover:text-ink")}
          onClick={() => onChange(t.value)}>{t.label}</button>
      ))}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3 text-sm text-muted">
      <span>{total.toLocaleString()} result{total === 1 ? "" : "s"} · page {page} of {pages}</span>
      <div className="flex gap-2">
        <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  );
}

export function Modal({ open, title, onClose, children, footer, wide }) {
  const id = useId();
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-0 sm:items-center sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby={id}
        className={cx("card max-h-[92vh] w-full overflow-auto rounded-b-none sm:rounded-xl", wide ? "sm:max-w-3xl" : "sm:max-w-lg")}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 id={id} className="text-sm font-semibold text-strong">{title}</h2>
          <button className="text-muted hover:text-strong" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
        </div>
        <div className="p-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

/** A button that asks for confirmation inline (no browser confirm dialogs). */
export function ConfirmButton({ children, confirmLabel = "Confirm", onConfirm, variant = "danger", size = "sm", busy, ...props }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <Button variant={variant} size={size} onClick={() => setAsking(true)} {...props}>{children}</Button>;
  return (
    <span className="inline-flex items-center gap-1">
      <Button variant={variant} size={size} busy={busy} onClick={async () => { await onConfirm(); setAsking(false); }}>{confirmLabel}</Button>
      <Button variant="ghost" size={size} onClick={() => setAsking(false)}>Cancel</Button>
    </span>
  );
}

export function InlineError({ message }) {
  if (!message) return null;
  return <div className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{message}</div>;
}

export function Table({ children, className }) {
  return (
    <div className="overflow-x-auto">
      <table className={cx("min-w-full divide-y divide-line", className)}>{children}</table>
    </div>
  );
}

export function Progress({ label }) {
  return (
    <div className="flex items-center gap-3 rounded-lg border border-brand/30 bg-brand/5 px-3 py-2 text-sm text-ink" role="status">
      <Spinner className="h-4 w-4 text-brand" /> {label}
    </div>
  );
}

export function KeyValue({ items }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
      {items.filter(Boolean).map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs uppercase tracking-wide text-muted">{k}</dt>
          <dd className="mt-0.5 break-words text-sm text-strong">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
