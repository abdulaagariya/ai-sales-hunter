import { useEffect, useState } from "react";
import { api, login } from "../lib/api";
import { useApp } from "../lib/app-state";
import BrandHeader from "../components/BrandHeader";
import { Button, Field, InlineError, Loading } from "../components/ui";

export default function Login() {
  const { signedIn } = useApp();
  const [setupRequired, setSetupRequired] = useState(null);
  const [statusError, setStatusError] = useState(null);
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const checkStatus = () => {
    setStatusError(null);
    api("/api/auth/status", { client: false })
      .then((s) => setSetupRequired(s.setup_required))
      .catch((e) => setStatusError(e.message));
  };
  useEffect(checkStatus, []);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    if (setupRequired && password !== confirm) { setError("Passwords do not match"); return; }
    setBusy(true);
    try {
      const res = setupRequired
        ? await api("/api/auth/setup", { method: "POST", body: { username, password }, client: false })
        : await login(username, password);
      await signedIn(res.access_token);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <BrandHeader />
        <div className="card p-6">
          {statusError ? (
            <div className="space-y-3 text-center">
              <InlineError message={statusError} />
              <Button variant="secondary" onClick={checkStatus}>Try again</Button>
            </div>
          ) : setupRequired === null ? <Loading label="Connecting…" /> : (
            <form onSubmit={submit} className="space-y-4">
              {setupRequired && (
                <p className="rounded-lg border border-brand/30 bg-brand/5 p-3 text-sm text-ink">
                  First run: create the administrator account. The password is stored only as a secure hash on this computer.
                </p>
              )}
              <Field label="Username">
                <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} />
              </Field>
              <Field label="Password" hint={setupRequired ? "At least 10 characters, with a letter and a number." : undefined}>
                <input className="input" type="password" autoComplete={setupRequired ? "new-password" : "current-password"}
                  value={password} onChange={(e) => setPassword(e.target.value)} required />
              </Field>
              {setupRequired && (
                <Field label="Repeat password">
                  <input className="input" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
                </Field>
              )}
              <InlineError message={error} />
              <Button type="submit" busy={busy} className="w-full">{setupRequired ? "Create account" : "Sign in"}</Button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
