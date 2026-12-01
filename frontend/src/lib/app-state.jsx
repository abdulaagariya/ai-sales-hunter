import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, onUnauthorized, session } from "./api";
import { applyBranding } from "./theme";

const AppContext = createContext(null);

export function AppProvider({ children }) {
  const [user, setUser] = useState(null);
  const [clients, setClients] = useState([]);
  const [clientId, setClientIdState] = useState(session.clientId);
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState(null);
  const [toasts, setToasts] = useState([]);

  const logout = useCallback(() => {
    session.token = null;
    setUser(null);
    setClients([]);
  }, []);

  const loadClients = useCallback(async () => {
    const list = await api("/api/clients", { client: false });
    setClients(list);
    const active = list.find((c) => String(c.id) === String(session.clientId) && c.is_active)
      || list.find((c) => c.is_active) || list[0];
    if (active) {
      session.clientId = active.id;
      setClientIdState(String(active.id));
    }
    return list;
  }, []);

  const boot = useCallback(async () => {
    setBooting(true);
    setBootError(null);
    try {
      if (session.token) {
        const me = await api("/api/auth/me", { client: false });
        setUser(me);
        if (!me.must_change_password) await loadClients();
      }
    } catch (e) {
      if (e.status === 401) logout();
      else setBootError(e.message);
    } finally {
      setBooting(false);
    }
  }, [loadClients, logout]);

  useEffect(() => { boot(); }, [boot]);
  useEffect(() => onUnauthorized(logout), [logout]);

  const client = useMemo(
    () => clients.find((c) => String(c.id) === String(clientId)) || null,
    [clients, clientId],
  );

  useEffect(() => {
    applyBranding(client?.branding);
    document.title = client ? `${client.name} · ${client.tagline || "AI Sales Hunter"}` : "AI Sales Hunter";
  }, [client]);

  const selectClient = useCallback((id) => {
    session.clientId = id;
    setClientIdState(String(id));
  }, []);

  const signedIn = useCallback(async (token) => {
    session.token = token;
    await boot();
  }, [boot]);

  const toast = useCallback((message, kind = "success") => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 7000 : 4000);
  }, []);

  const value = {
    user, clients, client, clientId, booting, bootError, toasts,
    logout, signedIn, selectClient, reloadClients: loadClients, toast, retryBoot: boot,
  };
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside <AppProvider>");
  return ctx;
}
