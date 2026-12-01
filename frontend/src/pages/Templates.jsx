import { useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { useAction, useApi } from "../lib/hooks";
import { Button, Card, ConfirmButton, Field, InlineError, PageHeader, Tabs } from "../components/ui";

const PLACEHOLDERS = ["business_name", "sender_name", "company_name", "category", "area", "brand", "brand_statement"];
const KINDS = [
  { key: "sales_intro", label: "Sales introduction" },
  { key: "followup", label: "Follow-up", hint: "Keep an opt-out line (“Reply STOP…”) in follow-ups." },
  { key: "permission_request", label: "Permission request (WhatsApp opt-in)", hint: "Sent first to businesses that have not opted in. Ask permission only; no offer details." },
];
const LANGS = [{ value: "en", label: "English" }, { value: "ar", label: "Arabic" }, { value: "hi", label: "Hindi" }];

export function fillTemplate(text, values) {
  return text.replace(/\{(\w+)\}/g, (m, k) => (values[k] !== undefined ? values[k] : m));
}

function fromMessaging(m) {
  const t = {
    en: { sales_intro: m.sales_intro_template || "", followup: m.followup_template || "", permission_request: m.permission_request_template || "" },
  };
  ["ar", "hi"].forEach((l) => {
    const x = m.localized_templates?.[l] || {};
    t[l] = { sales_intro: x.sales_intro || "", followup: x.followup || "", permission_request: x.permission_request || "" };
  });
  return t;
}

export default function Templates() {
  const { client, reloadClients, toast } = useApp();
  const m = client.messaging;
  const [lang, setLang] = useState("en");
  const [t, setT] = useState(() => fromMessaging(m));
  const [tone, setTone] = useState(m.proposal_tone);
  const act = useAction();
  const recommended = useApi(() => api("/api/templates/recommended", { client: false }), []);
  const rec = recommended.data?.[lang] || {};
  const useRecommended = (kind) => setT((cur) => ({ ...cur, [lang]: { ...cur[lang], [kind]: rec[kind] } }));
  const fillEmpty = () => setT((cur) => ({ ...cur, [lang]: Object.fromEntries(
    Object.entries(cur[lang]).map(([k, v]) => [k, v.trim() ? v : (rec[k] || "")])) }));
  const emptyCount = Object.values(t[lang]).filter((v) => !v.trim()).length;
  const sample = {
    business_name: "Al Noor Mobile Phones", sender_name: m.sender_name, company_name: client.name,
    category: (client.targeting.categories[0]?.label || "retailer").toLowerCase(), area: client.targeting.locations[0]?.name || "Dubai",
    brand: client.brands?.[0]?.name || client.name,
    brand_statement: client.brands?.[0]?.authorized_dealer ? `${client.brands[0].dealer_statement} ` : "",
  };
  const set = (kind) => (e) => setT({ ...t, [lang]: { ...t[lang], [kind]: e.target.value } });
  const save = () => act.run(async () => {
    const localized = {};
    ["ar", "hi"].forEach((l) => {
      const x = Object.fromEntries(Object.entries(t[l]).map(([k, v]) => [k, v.trim() || null]));
      if (Object.values(x).some(Boolean)) localized[l] = x;
    });
    await api(`/api/clients/${client.id}`, { method: "PATCH", client: false, body: { messaging: {
      ...m, sales_intro_template: t.en.sales_intro, followup_template: t.en.followup,
      permission_request_template: t.en.permission_request, localized_templates: localized, proposal_tone: tone } } });
    await reloadClients();
    toast("Templates saved");
  });
  const dir = lang === "ar" ? "rtl" : "ltr";
  return (
    <>
      <PageHeader title="Message Templates"
        subtitle={`Templates for ${client.name}. Placeholders are filled automatically. A person always reviews a message and presses Send.`}
        actions={<Button busy={act.busy} onClick={save}>Save templates</Button>} />
      <InlineError message={act.error} />
      <Tabs tabs={LANGS} value={lang} onChange={setLang} />
      <div className="mb-4 flex flex-wrap items-center gap-3 text-xs text-muted">
        <span>Recommended templates are short, polite, claim-free (no prices, stock or discounts) and include an opt-out line.</span>
        {emptyCount > 0 && recommended.data && (
          <Button size="sm" variant="secondary" onClick={fillEmpty}>Fill {emptyCount} empty field{emptyCount > 1 ? "s" : ""} with recommended</Button>
        )}
      </div>
      {lang === "hi" && <p className="mb-4 text-xs text-muted">Hindi follow-ups use these templates by default, because the local AI’s Hindi is unreliable.</p>}
      <div className="space-y-6">
        {KINDS.map((k) => (
          <Card key={k.key} title={k.label} actions={rec[k.key] && t[lang][k.key] !== rec[k.key] && (
            t[lang][k.key].trim()
              ? <ConfirmButton variant="secondary" confirmLabel="Replace with recommended" onConfirm={() => useRecommended(k.key)}>Use recommended</ConfirmButton>
              : <Button size="sm" variant="secondary" onClick={() => useRecommended(k.key)}>Use recommended</Button>)}>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <Field label="Template" hint={k.hint}>
                <textarea className="input min-h-[150px] text-sm leading-relaxed" dir={dir} value={t[lang][k.key]} onChange={set(k.key)}
                  placeholder={lang === "en" ? "" : "Leave empty if you do not use this language"} />
              </Field>
              <div>
                <span className="label">Preview (example business)</span>
                <div className="min-h-[150px] whitespace-pre-wrap rounded-lg border border-line bg-surface2/40 p-3 text-sm leading-relaxed text-strong" dir={dir}>
                  {t[lang][k.key] ? fillTemplate(t[lang][k.key], sample) : <span className="text-muted">No template</span>}
                </div>
              </div>
            </div>
          </Card>
        ))}
        <Card title="Proposal tone (used by the AI writer)">
          <textarea className="input min-h-[80px]" value={tone} onChange={(e) => setTone(e.target.value)} />
        </Card>
        <Card title="Placeholders">
          <div className="flex flex-wrap gap-2 text-xs">{PLACEHOLDERS.map((p) => <code key={p} className="rounded bg-surface2 px-2 py-1 text-strong">{`{${p}}`}</code>)}</div>
          <p className="mt-2 text-xs text-muted">Unknown placeholders are rejected when you save. {"{brand}"} is the recommended brand for multi-brand clients; {"{brand_statement}"} is filled only for brands marked “authorised dealer” in Settings → Brands, otherwise it stays empty.</p>
        </Card>
      </div>
    </>
  );
}
