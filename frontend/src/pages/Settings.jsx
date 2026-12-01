import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApp } from "../lib/app-state";
import { EMIRATES } from "../lib/client-helpers";
import { fmtDate } from "../lib/format";
import { useAction, useApi } from "../lib/hooks";
import {
  Async, Badge, Button, Card, ConfirmButton, Field, InlineError, PageHeader, Progress, Select, Table, Tabs,
} from "../components/ui";

const TABS = [
  { value: "profile", label: "Profile & branding" }, { value: "messaging", label: "WhatsApp & messaging" },
  { value: "targeting", label: "Targeting" }, { value: "brands", label: "Brands" },
  { value: "scoring", label: "Scoring rules" },
  { value: "catalog", label: "Product catalog" }, { value: "ai", label: "Local AI" },
  { value: "clients", label: "Clients" }, { value: "account", label: "Account" }, { value: "backups", label: "Backups & demo data" },
];
const list = (s) => s.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);
export const ACCENT_PRESETS = [
  { label: "Emerald (default)", color: "#10B981" },
  { label: "Gold (logo)", color: "#B8902C" },
];

/** Save one section of the active client's profile. */
function useSaveClient() {
  const { client, reloadClients, toast } = useApp();
  const act = useAction();
  const save = (body, msg = "Settings saved") => act.run(async () => {
    await api(`/api/clients/${client.id}`, { method: "PATCH", body, client: false });
    await reloadClients();
    toast(msg);
  });
  return { ...act, save };
}

function SaveBar({ act, onSave }) {
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
      <Button busy={act.busy} onClick={onSave}>Save</Button>
      <div className="flex-1"><InlineError message={act.error} /></div>
    </div>
  );
}

function ColorField({ label, value, onChange }) {
  return (
    <Field label={label}>
      <div className="flex items-center gap-2">
        <input type="color" value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} className="h-9 w-12 cursor-pointer rounded border border-line bg-transparent" aria-label={`${label} picker`} />
        <input className="input" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
      </div>
    </Field>
  );
}

function ProfileTab() {
  const { client, reloadClients, toast } = useApp();
  const [f, setF] = useState({ name: client.name, tagline: client.tagline || "", website: client.website || "", ...client.branding });
  const act = useSaveClient();
  const logoAct = useAction();
  const uploadLogo = (file) => logoAct.run(async () => {
    const form = new FormData();
    form.append("file", file);
    await api(`/api/clients/${client.id}/logo`, { method: "POST", form, client: false });
    await reloadClients();
    toast("Logo uploaded");
  });
  return (
    <Card title="Identity & brand">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Company name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Tagline"><input className="input" value={f.tagline} onChange={(e) => setF({ ...f, tagline: e.target.value })} /></Field>
        <Field label="Website"><input className="input" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} /></Field>
        <Field label="Logo" hint="PNG, JPEG or WebP, max 1 MB">
          <div className="flex items-center gap-3">
            {client.has_logo && <img src={`/api/clients/${client.id}/logo?v=${Date.now() % 100000}`} alt="Current logo" className="h-10 w-10 rounded object-contain" />}
            <input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Logo file"
              className="text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-surface2 file:px-3 file:py-2 file:text-strong"
              onChange={(e) => e.target.files?.[0] && uploadLogo(e.target.files[0])} />
          </div>
          <Button size="sm" variant="secondary" className="mt-2" busy={logoAct.busy} disabled={!client.website}
            title={client.website ? `Use the logo published on ${client.website}` : "Set the website first"}
            onClick={() => logoAct.run(async () => {
              await api(`/api/clients/${client.id}/logo/from-website`, { method: "POST", client: false });
              await reloadClients();
              toast("Logo imported from the website");
            })}>Import logo from website</Button>
        </Field>
        <div className="md:col-span-2">
          <span className="label" id="accent-presets">Accent</span>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-labelledby="accent-presets">
            {ACCENT_PRESETS.map((a) => {
              const active = f.primary_color.toUpperCase() === a.color;
              return (
                <button key={a.color} type="button" role="radio" aria-checked={active}
                  onClick={() => setF({ ...f, primary_color: a.color })}
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm transition ${active ? "border-strong text-strong" : "border-line text-ink hover:border-ink"}`}>
                  <span className="h-4 w-4 rounded-full" style={{ background: a.color }} aria-hidden="true" />
                  {a.label}
                </button>
              );
            })}
          </div>
          <p className="mt-1 text-xs text-muted">Click Save to apply.</p>
        </div>
        <ColorField label="Accent colour (custom)" value={f.primary_color} onChange={(v) => setF({ ...f, primary_color: v })} />
        <ColorField label="Text colour" value={f.secondary_color} onChange={(v) => setF({ ...f, secondary_color: v })} />
        <ColorField label="Background colour" value={f.background_color} onChange={(v) => setF({ ...f, background_color: v })} />
      </div>
      <InlineError message={logoAct.error} />
      <SaveBar act={act} onSave={() => act.save({
        name: f.name, tagline: f.tagline || null, website: f.website || null,
        branding: { primary_color: f.primary_color, secondary_color: f.secondary_color, background_color: f.background_color } })} />
    </Card>
  );
}

function MessagingTab() {
  const { client } = useApp();
  const [m, setM] = useState({ ...client.messaging });
  const act = useSaveClient();
  const set = (k) => (e) => setM({ ...m, [k]: e?.target ? e.target.value : e });
  return (
    <Card title="WhatsApp business profile & messaging">
      <p className="mb-4 rounded-lg border border-line bg-surface2/40 p-3 text-xs text-ink">
        Use a dedicated business WhatsApp number. Nothing is sent automatically: in Version 1 you open each prepared chat and press Send yourself.
        The number is not assumed to be registered with WhatsApp Business until you tick the confirmation below. Changing the number clears the confirmation.
      </p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Business WhatsApp number" hint="International or local format; validated on save">
          <input className="input" value={m.business_whatsapp_number} placeholder="+971 50 000 0000"
            onChange={(e) => setM({ ...m, business_whatsapp_number: e.target.value, whatsapp_number_confirmed: false })} /></Field>
        <Field label="Country code"><input className="input" value={m.country_code} onChange={set("country_code")} /></Field>
        <div className="md:col-span-2">
          <label className="flex items-start gap-2 rounded-lg border border-line p-3 text-sm text-ink">
            <input type="checkbox" className="mt-1" checked={m.whatsapp_number_confirmed}
              onChange={(e) => setM({ ...m, whatsapp_number_confirmed: e.target.checked })} />
            <span>I confirm this number is a registered <strong>WhatsApp Business</strong> account dedicated to this business, and that it (not a personal account) is the one logged in where chats will open. Chats cannot be opened until this is confirmed.</span>
          </label>
        </div>
        <Field label="Max WhatsApp chats per day" hint="Prevents bulk messaging">
          <input className="input" type="number" min={1} max={200} value={m.daily_whatsapp_limit} onChange={(e) => setM({ ...m, daily_whatsapp_limit: Number(e.target.value) })} /></Field>
        <Field label="Business display name"><input className="input" value={m.display_name} onChange={set("display_name")} /></Field>
        <Field label="Sender name"><input className="input" value={m.sender_name} onChange={set("sender_name")} /></Field>
        <Field label="Default message language">
          <Select value={m.default_language} onChange={set("default_language")} options={[{ value: "en", label: "English" }, { value: "ar", label: "Arabic" }, { value: "hi", label: "Hindi" }]} /></Field>
        <Field label="Days between follow-ups"><input className="input" type="number" min={1} max={60} value={m.followup_interval_days} onChange={(e) => setM({ ...m, followup_interval_days: Number(e.target.value) })} /></Field>
        <Field label="Maximum follow-ups per lead"><input className="input" type="number" min={0} max={10} value={m.max_followups} onChange={(e) => setM({ ...m, max_followups: Number(e.target.value) })} /></Field>
        <div className="md:col-span-2"><Field label="Value proposition (what you offer)" hint="Used by the AI writers. Facts only: no prices or promises you cannot keep.">
          <textarea className="input min-h-[80px]" value={m.value_proposition} onChange={set("value_proposition")} /></Field></div>
      </div>
      <p className="mt-3 text-xs text-muted">Edit message wording under Message Templates.</p>
      <SaveBar act={act} onSave={() => act.save({ messaging: m })} />
    </Card>
  );
}

function TargetingTab() {
  const { client } = useApp();
  const t = client.targeting;
  const [cats, setCats] = useState(t.categories.map((c) => ({ ...c, keywords: c.keywords.join(", "), osm_filters: c.osm_filters.join(", ") })));
  const [locs, setLocs] = useState(t.locations.map((l) => ({ ...l, bbox: l.bbox ? l.bbox.join(", ") : "" })));
  const [general, setGeneral] = useState(t.general_category || "");
  const act = useSaveClient();
  const upd = (arr, setArr, i, k) => (e) => setArr(arr.map((x, j) => (j === i ? { ...x, [k]: e?.target ? e.target.value : e } : x)));
  const save = () => {
    const parsed = {
      categories: cats.map((c) => ({ key: c.key.trim(), label: c.label.trim(), keywords: list(c.keywords), osm_filters: list(c.osm_filters) })),
      locations: locs.map((l) => ({ name: l.name.trim(), emirate: l.emirate || null, bbox: l.bbox.trim() ? l.bbox.split(",").map(Number) : null })),
      general_category: general || null,
    };
    return act.save({ targeting: parsed });
  };
  return (
    <div className="space-y-6">
      <Card title="Target business categories" bodyClass="p-0">
        <Table>
          <thead><tr><th className="th">Key</th><th className="th">Label</th><th className="th">Website keywords</th><th className="th">OpenStreetMap filters</th><th className="th" /></tr></thead>
          <tbody className="divide-y divide-line">
            {cats.map((c, i) => (
              <tr key={i}>
                <td className="td"><input className="input w-44" value={c.key} onChange={upd(cats, setCats, i, "key")} aria-label="Category key" /></td>
                <td className="td"><input className="input w-48" value={c.label} onChange={upd(cats, setCats, i, "label")} aria-label="Category label" /></td>
                <td className="td"><input className="input min-w-[14rem]" value={c.keywords} onChange={upd(cats, setCats, i, "keywords")} aria-label="Keywords" /></td>
                <td className="td"><input className="input min-w-[14rem] font-mono text-xs" value={c.osm_filters} onChange={upd(cats, setCats, i, "osm_filters")} placeholder="shop=electronics" aria-label="Map filters" /></td>
                <td className="td"><Button size="sm" variant="ghost" onClick={() => setCats(cats.filter((_, j) => j !== i))}>Remove</Button></td>
              </tr>
            ))}
          </tbody>
        </Table>
        <div className="flex flex-wrap items-end gap-3 border-t border-line p-4">
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setCats([...cats, { key: "", label: "", keywords: "", osm_filters: "" }])}>Add category</Button>
          <Field label="General category (for broad sellers)">
            <Select value={general} onChange={setGeneral} options={cats.filter((c) => c.key).map((c) => ({ value: c.key, label: c.label || c.key }))} placeholder="None" /></Field>
        </div>
        <p className="px-4 pb-4 text-xs text-muted">Keys: lowercase letters, numbers and _. Map filters: key=value, joined with + when all must match (e.g. shop=wholesale+wholesale=electronics).</p>
      </Card>
      <Card title="Target locations" bodyClass="p-0">
        <Table>
          <thead><tr><th className="th">Name</th><th className="th">Emirate</th><th className="th">Map box: south, west, north, east</th><th className="th" /></tr></thead>
          <tbody className="divide-y divide-line">
            {locs.map((l, i) => (
              <tr key={i}>
                <td className="td"><input className="input w-44" value={l.name} onChange={upd(locs, setLocs, i, "name")} aria-label="Location name" /></td>
                <td className="td"><Select className="w-44" value={l.emirate || ""} onChange={upd(locs, setLocs, i, "emirate")} options={EMIRATES.map((e) => ({ value: e, label: e }))} placeholder="—" aria-label="Emirate" /></td>
                <td className="td"><input className="input min-w-[16rem] font-mono text-xs" value={l.bbox} onChange={upd(locs, setLocs, i, "bbox")} placeholder="25.25, 55.29, 25.29, 55.34" aria-label="Map box" /></td>
                <td className="td"><Button size="sm" variant="ghost" onClick={() => setLocs(locs.filter((_, j) => j !== i))}>Remove</Button></td>
              </tr>
            ))}
          </tbody>
        </Table>
        <div className="border-t border-line p-4">
          <Button size="sm" variant="secondary" icon="plus" onClick={() => setLocs([...locs, { name: "", emirate: "", bbox: "" }])}>Add location</Button>
        </div>
      </Card>
      <SaveBar act={act} onSave={save} />
    </div>
  );
}

function BrandsTab() {
  const { client } = useApp();
  const cats = client.targeting.categories;
  const [brands, setBrands] = useState((client.brands || []).map((b) => ({ ...b, keywords: b.keywords.join(", "),
    dealer_statement: b.dealer_statement || "", approved_claims: b.approved_claims || "" })));
  const act = useSaveClient();
  const upd = (i, k, v) => setBrands(brands.map((b, j) => (j === i ? { ...b, [k]: v } : b)));
  const toggleCat = (i, key) => {
    const b = brands[i];
    upd(i, "categories", b.categories.includes(key) ? b.categories.filter((c) => c !== key) : [...b.categories, key]);
  };
  const save = () => act.save({ brands: brands.map((b) => ({
    key: b.key.trim(), name: b.name.trim(), priority: b.priority || "normal", categories: b.categories, keywords: list(b.keywords),
    authorized_dealer: b.authorized_dealer, dealer_statement: b.dealer_statement.trim() || null,
    approved_claims: b.approved_claims.trim() || null })) }, "Brands saved");
  return (
    <div className="space-y-6">
      <Card title="Brands this client sells">
        <p className="text-sm text-ink">For multi-brand sellers. Each business is matched to the brand that fits it best, and proposals recommend that brand.
          Leave empty for a single-brand client.</p>
        <p className="mt-2 rounded-lg border border-warm/40 bg-warm/10 p-3 text-xs text-warm">
          Messages never claim authorisation, official partnership, prices, stock or discounts, except the exact wording you enter below for a brand you are authorised to sell.
        </p>
      </Card>
      {brands.map((b, i) => (
        <Card key={i} title={b.name || "New brand"} actions={
          <Button size="sm" variant="ghost" onClick={() => setBrands(brands.filter((_, j) => j !== i))}>Remove brand</Button>}>
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <Field label="Brand name"><input className="input" value={b.name} onChange={(e) => upd(i, "name", e.target.value)} /></Field>
              <Field label="Key" hint="lowercase letters, numbers, _"><input className="input" value={b.key} onChange={(e) => upd(i, "key", e.target.value.toLowerCase())} /></Field>
              <Field label="Signal keywords" hint="Words that suggest a fit, comma-separated"><input className="input" value={b.keywords} onChange={(e) => upd(i, "keywords", e.target.value)} /></Field>
            </div>
            <Field label="Brand priority" hint="High: recommended first when several brands fit, and a score bonus. Normal: no bonus. Low: recommended last.">
              <Select className="max-w-xs" value={b.priority || "normal"} onChange={(v) => upd(i, "priority", v)}
                options={[{ value: "high", label: "High" }, { value: "normal", label: "Normal" }, { value: "low", label: "Low" }]} />
            </Field>
            <div>
              <span className="label">Target categories for {b.name || "this brand"}</span>
              <div className="flex flex-wrap gap-2">
                {cats.map((c) => (
                  <label key={c.key} className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs ${b.categories.includes(c.key) ? "border-brand/60 bg-brand/10 text-strong" : "border-line text-ink"}`}>
                    <input type="checkbox" className="sr-only" checked={b.categories.includes(c.key)} onChange={() => toggleCat(i, c.key)} />
                    {c.label}
                  </label>
                ))}
              </div>
            </div>
            <div className="rounded-lg border border-line p-3">
              <label className="flex items-start gap-2 text-sm text-ink">
                <input type="checkbox" className="mt-1" checked={b.authorized_dealer} onChange={(e) => upd(i, "authorized_dealer", e.target.checked)} />
                <span><strong className="text-strong">We are an authorised dealer for {b.name || "this brand"}</strong> (tick only if you hold written authorisation)</span>
              </label>
              {b.authorized_dealer && (
                <div className="mt-3"><Field label="Exact wording allowed in messages" hint="Used word-for-word, e.g. “We are an authorised ExampleAir reseller in the UAE.”">
                  <input className="input" value={b.dealer_statement} onChange={(e) => upd(i, "dealer_statement", e.target.value)} /></Field></div>
              )}
              <div className="mt-3"><Field label="Other approved wording (optional)" hint="Offers, availability or pricing statements you approve, used word-for-word. Leave empty if none.">
                <input className="input" value={b.approved_claims} onChange={(e) => upd(i, "approved_claims", e.target.value)} /></Field></div>
            </div>
          </div>
        </Card>
      ))}
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" icon="plus" onClick={() => setBrands([...brands, { key: "", name: "", priority: "normal", categories: [], keywords: "",
          authorized_dealer: false, dealer_statement: "", approved_claims: "" }])}>Add brand</Button>
      </div>
      <SaveBar act={act} onSave={save} />
      <p className="text-xs text-muted">After changing priorities, use “Re-score all leads” in Lead Management so scores and brand badges update.</p>
    </div>
  );
}

function ScoringTab() {
  const { client } = useApp();
  const r = client.scoring_rules;
  const [rules, setRules] = useState({ ...r, brand_keywords: r.brand_keywords.join(", "), product_keywords: r.product_keywords.join(", "), exclude_keywords: r.exclude_keywords.join(", ") });
  const act = useSaveClient();
  const num = (k) => (e) => setRules({ ...rules, [k]: Number(e.target.value) });
  const mapNum = (k, key) => (e) => setRules({ ...rules, [k]: { ...rules[k], [key]: Number(e.target.value) } });
  const save = () => {
    const clean = (obj) => Object.fromEntries(Object.entries(obj).filter(([, v]) => v > 0));
    return act.save({ scoring_rules: {
      ...rules, category_points: clean(rules.category_points), location_points: clean(rules.location_points),
      brand_keywords: list(rules.brand_keywords), product_keywords: list(rules.product_keywords), exclude_keywords: list(rules.exclude_keywords) } });
  };
  const pts = (label, k, max) => <Field label={label}><input className="input" type="number" min={0} max={max} value={rules[k]} onChange={num(k)} /></Field>;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card title="Points per category (0–40)">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {client.targeting.categories.map((c) => (
              <Field key={c.key} label={c.label}><input className="input" type="number" min={0} max={40} value={rules.category_points[c.key] || 0} onChange={mapNum("category_points", c.key)} /></Field>
            ))}
          </div>
        </Card>
        <Card title="Points per location (0–20)">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {client.targeting.locations.map((l) => (
              <Field key={l.name} label={l.name}><input className="input" type="number" min={0} max={20} value={rules.location_points[l.name] || 0} onChange={mapNum("location_points", l.name)} /></Field>
            ))}
          </div>
        </Card>
      </div>
      <Card title="Signals, keywords & thresholds">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {pts("Has website", "has_website", 30)}{pts("Has phone", "has_phone", 30)}{pts("Published WhatsApp", "has_whatsapp", 30)}
          {pts("Has email", "has_email", 30)}{pts("Confirmed on official source", "verified_source", 30)}
          {pts("Brand match (max)", "brand_match_points", 40)}{pts("Product match (max)", "product_match_points", 40)}
          {pts("Poor-fit penalty", "exclude_penalty", 100)}{pts("HOT from", "hot_threshold", 100)}{pts("WARM from", "warm_threshold", 99)}
        </div>
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
          <Field label="Relevant brands"><textarea className="input min-h-[90px]" value={rules.brand_keywords} onChange={(e) => setRules({ ...rules, brand_keywords: e.target.value })} /></Field>
          <Field label="Relevant products"><textarea className="input min-h-[90px]" value={rules.product_keywords} onChange={(e) => setRules({ ...rules, product_keywords: e.target.value })} /></Field>
          <Field label="Poor-fit words"><textarea className="input min-h-[90px]" value={rules.exclude_keywords} onChange={(e) => setRules({ ...rules, exclude_keywords: e.target.value })} /></Field>
        </div>
        <SaveBar act={act} onSave={save} />
        <p className="mt-2 text-xs text-muted">After saving, use “Re-score all leads” in Lead Management to apply the new rules.</p>
      </Card>
    </div>
  );
}

function CatalogTab() {
  const { client } = useApp();
  const [c, setC] = useState({ ...client.catalog, url: client.catalog.url || "" });
  const act = useSaveClient();
  return (
    <Card title="Product catalog source">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Type"><Select value={c.type} onChange={(v) => setC({ ...c, type: v })}
          options={[{ value: "none", label: "None" }, { value: "woocommerce", label: "WooCommerce store (read-only)" }, { value: "csv", label: "CSV upload" }]} /></Field>
        <Field label="Store URL"><input className="input" value={c.url} onChange={(e) => setC({ ...c, url: e.target.value })} placeholder="https://store.example" /></Field>
      </div>
      <p className="mt-3 text-xs text-muted">WooCommerce: a read-only sync of the public Store API (no passwords, nothing on the website is changed). CSV: upload your price list. Run the sync or import on the <Link className="link" to="/products">Product Catalog</Link> page.</p>
      <SaveBar act={act} onSave={() => act.save({ catalog: { type: c.type, url: c.url || null } })} />
    </Card>
  );
}

function AiTab() {
  const { toast } = useApp();
  const status = useApi(() => api("/api/system/ai/status", { client: false }), []);
  const settings = useApi(() => api("/api/system/settings", { client: false }), []);
  const [pull, setPull] = useState(null);
  const act = useAction();
  const setModel = (model) => act.run(async () => {
    await api("/api/system/settings", { method: "PUT", client: false, body: { ...settings.data, ollama_model: model } });
    toast(`AI model set to ${model}`);
    settings.reload(); status.reload();
  });
  const startPull = (model) => act.run(async () => {
    await api("/api/system/ai/pull", { method: "POST", client: false, body: { model } });
    const poll = async () => {
      try {
        const j = await api(`/api/system/ai/pull/${model}`, { client: false });
        setPull(j);
        if (!j.done) setTimeout(poll, 1500);
        else { toast(j.error ? `Download failed: ${j.error}` : `${model} installed`, j.error ? "error" : "success"); status.reload(); }
      } catch (e) { setPull({ model, error: e.message, done: true }); }
    };
    poll();
  });
  return (
    <Card title="Local AI model (shared by all clients on this PC)">
      <Async state={status}>
        {(s) => {
          const installed = new Set(s.installed_models.map((m) => m.name));
          return (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <Badge tone={s.reachable ? "brand" : "danger"}>{s.reachable ? `Ollama ${s.version} running` : "Ollama not running"}</Badge>
                <Badge>Selected: {s.configured_model}</Badge>
                {s.active_model && s.active_model !== s.configured_model && <Badge tone="warn">Using fallback {s.active_model}</Badge>}
              </div>
              {s.message && <p className="text-sm text-warm">{s.message}</p>}
              <Table>
                <thead><tr><th className="th">Model</th><th className="th">Download</th><th className="th">Notes</th><th className="th">Status</th><th className="th" /></tr></thead>
                <tbody className="divide-y divide-line">
                  {s.recommended_models.map((m) => (
                    <tr key={m.name}>
                      <td className="td font-medium text-strong">{m.name}{m.default && <span className="ml-2 text-xs text-brand">default</span>}</td>
                      <td className="td">{m.size_gb} GB</td>
                      <td className="td max-w-sm text-xs text-ink">{m.note}</td>
                      <td className="td">{installed.has(m.name) ? <Badge tone="brand">Installed</Badge> : <Badge>Not installed</Badge>}</td>
                      <td className="td whitespace-nowrap text-right">
                        {installed.has(m.name)
                          ? <Button size="sm" variant={s.configured_model === m.name ? "ghost" : "secondary"} disabled={s.configured_model === m.name} busy={act.busy} onClick={() => setModel(m.name)}>
                              {s.configured_model === m.name ? "In use" : "Use this model"}</Button>
                          : <Button size="sm" variant="secondary" disabled={!s.reachable || (pull && !pull.done)} onClick={() => startPull(m.name)}>Download {m.size_gb} GB</Button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              {pull && !pull.done && <Progress label={`Downloading ${pull.model}: ${pull.percent}% (${pull.status})`} />}
              {pull?.error && <InlineError message={pull.error} />}
              <InlineError message={act.error} />
            </div>
          );
        }}
      </Async>
    </Card>
  );
}

function ClientsTab() {
  const { clients, client, reloadClients, selectClient, toast } = useApp();
  const [f, setF] = useState({ slug: "", name: "" });
  const act = useAction();
  const create = (e) => {
    e.preventDefault();
    act.run(async () => {
      // Start from the current client's settings; adjust targeting & branding afterwards.
      const { id, has_logo, is_active, slug, ...base } = client;
      const created = await api("/api/clients", { method: "POST", client: false, body: {
        ...base, slug: f.slug, name: f.name, tagline: base.tagline,
        messaging: { ...base.messaging, display_name: f.name, business_whatsapp_number: "" } } });
      await reloadClients();
      selectClient(created.id);
      toast(`Client “${f.name}” created. Now adjust its branding, targeting and scoring.`);
      setF({ slug: "", name: "" });
    });
  };
  const toggle = (c) => act.run(async () => {
    await api(`/api/clients/${c.id}`, { method: "PATCH", client: false, body: { is_active: !c.is_active } });
    await reloadClients();
  });
  return (
    <div className="space-y-6">
      <Card title="Client profiles" bodyClass="p-0">
        <Table>
          <thead><tr><th className="th">Client</th><th className="th">Slug</th><th className="th">Categories</th><th className="th">Status</th><th className="th" /></tr></thead>
          <tbody className="divide-y divide-line">
            {clients.map((c) => (
              <tr key={c.id}>
                <td className="td font-medium text-strong"><span className="mr-2 inline-block h-3 w-3 rounded-full align-middle" style={{ background: c.branding.primary_color }} />{c.name}</td>
                <td className="td text-xs text-muted">{c.slug}</td>
                <td className="td text-xs text-ink">{c.targeting.categories.map((x) => x.label).join(", ")}</td>
                <td className="td"><Badge tone={c.is_active ? "brand" : "neutral"}>{c.is_active ? "Active" : "Inactive"}</Badge></td>
                <td className="td whitespace-nowrap text-right">
                  {c.is_active && String(c.id) !== String(client.id) && <Button size="sm" variant="secondary" onClick={() => selectClient(c.id)}>Switch to</Button>}
                  {String(c.id) !== String(client.id) && <Button size="sm" variant="ghost" onClick={() => toggle(c)}>{c.is_active ? "Deactivate" : "Activate"}</Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>
      <Card title="Add a client">
        <form onSubmit={create} className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_auto]">
          <Field label="Company name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} /></Field>
          <Field label="Short ID (slug)" hint="lowercase letters, numbers and -"><input className="input" value={f.slug} pattern="[a-z0-9][a-z0-9-]{1,47}"
            onChange={(e) => setF({ ...f, slug: e.target.value.toLowerCase() })} required /></Field>
          <div className="flex items-end"><Button type="submit" busy={act.busy} icon="plus" className="w-full">Create</Button></div>
        </form>
        <p className="mt-3 text-xs text-muted">The new client starts with a copy of the current client’s settings. Its leads and data are completely separate.</p>
        <InlineError message={act.error} />
      </Card>
    </div>
  );
}

function AccountTab() {
  const { toast } = useApp();
  const [f, setF] = useState({ current: "", next: "", repeat: "" });
  const act = useAction();
  const submit = (e) => {
    e.preventDefault();
    if (f.next !== f.repeat) { act.setError("New passwords do not match"); return; }
    act.run(async () => {
      await api("/api/auth/change-password", { method: "POST", client: false, body: { current_password: f.current, new_password: f.next } });
      setF({ current: "", next: "", repeat: "" });
      toast("Password changed");
    });
  };
  return (
    <Card title="Change password">
      <form onSubmit={submit} className="max-w-sm space-y-3">
        <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} required /></Field>
        <Field label="New password" hint="At least 10 characters, with a letter and a number"><input className="input" type="password" autoComplete="new-password" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} required /></Field>
        <Field label="Repeat new password"><input className="input" type="password" autoComplete="new-password" value={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.value })} required /></Field>
        <InlineError message={act.error} />
        <Button type="submit" busy={act.busy}>Change password</Button>
      </form>
    </Card>
  );
}

function DemoCard() {
  const { client, toast } = useApp();
  const status = useApi(() => api("/api/demo"), [client.id]);
  const act = useAction();
  const n = status.data?.demo_businesses || 0;
  return (
    <Card title={`Demo data for ${client.name}`}>
      <div className="space-y-3 text-sm text-ink">
        <p>Demo businesses are fictional (names end with “(Demo)”, websites end with <code>.example</code>), carry a <strong className="text-warm">DEMO</strong> badge everywhere, and can never be contacted. Use them to show the system; delete them before real use.</p>
        <p className="text-strong">{status.loading ? "Checking…" : n ? `${n} demo businesses are loaded.` : "No demo data is loaded."}</p>
        <InlineError message={act.error} />
        <div className="flex flex-wrap gap-2">
          {n === 0 && <Button variant="secondary" busy={act.busy} onClick={() => act.run(async () => {
            const r = await api("/api/demo", { method: "POST" });
            toast(`Loaded ${r.created} demo businesses`);
            status.reload();
          })}>Load demo data</Button>}
          {n > 0 && <ConfirmButton confirmLabel={`Yes, delete all ${n} demo businesses`} busy={act.busy}
            onConfirm={() => act.run(async () => {
              const r = await api("/api/demo", { method: "DELETE" });
              toast(`Deleted ${r.deleted} demo businesses and all their records`);
              status.reload();
            })}>Delete all demo data</ConfirmButton>}
        </div>
        <p className="text-xs text-muted">Only records marked as demo are deleted. Your real businesses, leads, products and settings are not touched.</p>
      </div>
    </Card>
  );
}

function BackupsTab() {
  const { toast } = useApp();
  const backups = useApi(() => api("/api/backups", { client: false }), []);
  const info = useApi(() => api("/api/backups-info", { client: false }), []);
  const act = useAction();
  return (
    <div className="space-y-6">
    <Card title="Database backups" actions={<Button size="sm" icon="download" busy={act.busy} onClick={() => act.run(async () => {
      const b = await api("/api/backups", { method: "POST", client: false });
      toast(`Backup saved: ${b.filename}`);
      backups.reload(); info.reload();
    })}>Backup now</Button>} bodyClass="p-0">
      <div className="space-y-2 border-b border-line p-4 text-sm text-ink">
        <p>Backups are complete copies of the database. One is made automatically each day when the system starts (the newest {info.data?.keep_automatic || 30} are kept).</p>
        {info.data && <p>Saved in: <code className="break-all rounded bg-surface2 px-2 py-0.5 text-strong">{info.data.folder}</code></p>}
        <p className="text-xs text-muted">To keep a copy elsewhere: open that folder in File Explorer and copy the newest <code>.db</code> file to a USB drive, or drag it into Google Drive (drive.google.com → New → File upload). Backups contain customer data: keep them private.</p>
      </div>
      <InlineError message={act.error} />
      <Async state={backups} empty={(d) => d.length === 0} emptyTitle="No backups yet" emptyMessage="Backups are full copies of the database, saved in data/backups on this PC.">
        {(items) => (
          <Table>
            <thead><tr><th className="th">File</th><th className="th">Size</th><th className="th">Created</th><th className="th" /></tr></thead>
            <tbody className="divide-y divide-line">
              {items.map((b) => (
                <tr key={b.filename}>
                  <td className="td font-mono text-xs text-strong">{b.filename}</td>
                  <td className="td">{(b.size_bytes / 1024).toFixed(0)} KB</td>
                  <td className="td">{fmtDate(b.created_at, true)}</td>
                  <td className="td text-right"><Button size="sm" variant="secondary" icon="download"
                    onClick={() => download(`/api/backups/${b.filename}`, b.filename).catch((e) => toast(e.message, "error"))}>Download</Button></td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Async>
    </Card>
    <DemoCard />
    </div>
  );
}

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "profile";
  const { client } = useApp();
  const panels = { profile: ProfileTab, messaging: MessagingTab, targeting: TargetingTab, brands: BrandsTab, scoring: ScoringTab,
    catalog: CatalogTab, ai: AiTab, clients: ClientsTab, account: AccountTab, backups: BackupsTab };
  const Panel = panels[tab] || ProfileTab;
  return (
    <>
      <PageHeader title="Settings" subtitle={`White-label configuration for ${client.name}, plus machine-wide AI, account and backup settings.`} />
      <Tabs tabs={TABS} value={tab} onChange={(v) => setParams({ tab: v })} />
      <Panel key={`${tab}-${client.id}`} />
    </>
  );
}
