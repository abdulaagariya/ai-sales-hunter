import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppProvider, useApp } from "./lib/app-state";
import Layout from "./components/Layout";
import { Button, EmptyState, ErrorState, Loading } from "./components/ui";
import Login from "./pages/Login";
import ChangePassword from "./pages/ChangePassword";
import Overview from "./pages/Overview";
import Hunter from "./pages/Hunter";
import Discovery from "./pages/Discovery";
import Contacts from "./pages/Contacts";
import { HotLeads, LeadManagement } from "./pages/Leads";
import Profiles from "./pages/Profiles";
import BusinessProfile from "./pages/BusinessProfile";
import Agents from "./pages/Agents";
import Templates from "./pages/Templates";
import Outreach, { Composer } from "./pages/Outreach";
import Followups from "./pages/Followups";
import Analytics from "./pages/Analytics";
import Sources from "./pages/Sources";
import Products from "./pages/Products";
import Logs from "./pages/Logs";
import Settings from "./pages/Settings";

function Gate() {
  const { user, client, booting, bootError, retryBoot, logout } = useApp();
  if (booting) return <div className="flex min-h-screen items-center justify-center"><Loading label="Starting…" /></div>;
  if (bootError) return <div className="mx-auto mt-24 max-w-lg px-4"><ErrorState error={{ message: bootError }} onRetry={retryBoot} /></div>;
  if (!user) return <Login />;
  if (user.must_change_password) return <ChangePassword />;
  if (!client) {
    return (
      <div className="mx-auto mt-24 max-w-lg px-4">
        <EmptyState title="No active client profile" message="Ask an administrator to activate a client profile."
          action={<Button variant="secondary" onClick={logout}>Sign out</Button>} />
      </div>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="hunter" element={<Hunter />} />
        <Route path="discovery" element={<Discovery />} />
        <Route path="contacts" element={<Contacts />} />
        <Route path="leads" element={<LeadManagement />} />
        <Route path="hot-leads" element={<HotLeads />} />
        <Route path="profiles" element={<Profiles />} />
        <Route path="businesses/:id" element={<BusinessProfile />} />
        <Route path="agents" element={<Agents />} />
        <Route path="outreach" element={<Outreach />} />
        <Route path="outreach/:id" element={<Composer />} />
        <Route path="templates" element={<Templates />} />
        <Route path="followups" element={<Followups />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="products" element={<Products />} />
        <Route path="sources" element={<Sources />} />
        <Route path="logs" element={<Logs />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AppProvider><Gate /></AppProvider>
    </BrowserRouter>
  );
}
