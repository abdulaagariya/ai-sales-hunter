import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import LeadTable from "../components/LeadTable";
import { Button, PageHeader, Tabs } from "../components/ui";

export function LeadManagement() {
  const [params] = useSearchParams();
  const status = params.get("status") || undefined;
  const { toast } = useApp();
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const scoreAll = async () => {
    setBusy(true);
    try {
      const r = await api("/api/intelligence/score-all", { method: "POST", body: {} });
      toast(`Scored ${r.scored} leads: ${r.HOT} hot, ${r.WARM} warm, ${r.COLD} cold`);
      setVersion((v) => v + 1);
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title="Lead Management" subtitle="Your CRM: search, filter, sort and export every business found for this client."
        actions={<Button icon="sparkle" busy={busy} onClick={scoreAll}>Re-score all leads</Button>} />
      <LeadTable key={`${status}-${version}`} fixedFilters={status ? { status } : {}} title={status ? `Status: ${status}` : "All leads"} />
    </>
  );
}

export function HotLeads() {
  const [temp, setTemp] = useState("HOT");
  return (
    <>
      <PageHeader title="Hot Leads" subtitle="The best-qualified businesses, highest score first. Every score is explained on the business profile." />
      <Tabs value={temp} onChange={setTemp} tabs={[{ value: "HOT", label: "Hot (75+)" }, { value: "WARM", label: "Warm (40–74)" }]} />
      <LeadTable key={temp} fixedFilters={{ temperature: temp }} initialSort="score" title={`${temp === "HOT" ? "Hot" : "Warm"} leads`} />
    </>
  );
}
