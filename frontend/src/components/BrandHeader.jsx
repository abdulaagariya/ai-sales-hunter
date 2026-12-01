import { useEffect, useState } from "react";
import { session } from "../lib/api";
import { applyBranding } from "../lib/theme";

/** Logo + name of the active client for screens shown before sign-in.
 *  Falls back to "AI Sales Hunter" when no client is configured or the API is unreachable. */
export default function BrandHeader({ subtitle }) {
  const [brand, setBrand] = useState(null);
  useEffect(() => {
    let stop = false;
    const qs = session.clientId ? `?client_id=${encodeURIComponent(session.clientId)}` : "";
    fetch(`/api/auth/branding${qs}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((b) => {
        if (stop || !b) return;
        setBrand(b);
        applyBranding(b.branding);
      })
      .catch(() => {});
    return () => { stop = true; };
  }, []);
  const name = brand?.name || "AI Sales Hunter";
  const initials = name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <div className="mb-8 text-center">
      {brand?.has_logo ? (
        <img src={`/api/clients/${brand.id}/logo`} alt={`${name} logo`} className="mx-auto mb-4 h-16 w-16 rounded-xl object-contain" />
      ) : (
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-xl bg-brand/15 text-lg font-bold text-brand" aria-hidden="true">
          {brand ? initials : "AI"}
        </div>
      )}
      <h1 className="text-xl font-semibold uppercase tracking-wider text-ink" data-testid="brand-name">{name}</h1>
      <p className="mt-1 text-sm text-muted">{brand?.tagline || subtitle || "B2B sales intelligence · local & private"}</p>
    </div>
  );
}
