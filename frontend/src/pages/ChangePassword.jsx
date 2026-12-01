import { useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-state";
import { useAction } from "../lib/hooks";
import BrandHeader from "../components/BrandHeader";
import { Button, Field, InlineError } from "../components/ui";

/** Shown instead of the app while the account still uses a default / weak password. */
export default function ChangePassword() {
  const { user, retryBoot, logout } = useApp();
  const [f, setF] = useState({ current: "", next: "", repeat: "" });
  const act = useAction();
  const submit = (e) => {
    e.preventDefault();
    if (f.next !== f.repeat) { act.setError("New passwords do not match"); return; }
    act.run(async () => {
      await api("/api/auth/change-password", { method: "POST", client: false,
        body: { current_password: f.current, new_password: f.next } });
      await retryBoot();
    });
  };
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <BrandHeader />
        <div className="card p-6">
          <h2 className="text-lg font-semibold text-ink">Change your password</h2>
          <p className="mt-2 text-sm text-ink/80">
            The account <strong className="text-strong">{user?.username}</strong> is using a default or easy-to-guess password.
            Choose a new one before using the system.
          </p>
          <form onSubmit={submit} className="mt-5 space-y-3">
            <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} required /></Field>
            <Field label="New password" hint="At least 10 characters, with a letter and a number. Not a common password and not containing your username.">
              <input className="input" type="password" autoComplete="new-password" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} required /></Field>
            <Field label="Repeat new password"><input className="input" type="password" autoComplete="new-password" value={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.value })} required /></Field>
            <InlineError message={act.error} />
            <Button type="submit" busy={act.busy} className="w-full">Save new password</Button>
            <Button type="button" variant="ghost" className="w-full" onClick={logout}>Sign out</Button>
          </form>
        </div>
      </div>
    </div>
  );
}
