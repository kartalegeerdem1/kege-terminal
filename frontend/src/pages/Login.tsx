import { useState, type FormEvent } from "react";
import { Activity } from "lucide-react";
import { api } from "../lib/api";
import { Button, ErrorBox, Field, inputCls } from "../components/ui";

export default function Login({ adminExists, onDone }: { adminExists: boolean; onDone: () => void }) {
  const [u, setU] = useState("admin");
  const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { await api("/auth/login", { method: "POST", body: { username: u, password: p } }); onDone(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="safe-top grid min-h-full place-items-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-lg border border-line bg-surface p-6">
        <div className="mb-5 flex items-center gap-2">
          <Activity className="h-5 w-5 text-bull" aria-hidden />
          <h1 className="text-sm font-bold tracking-[0.18em]">KEGE TERMINAL</h1>
        </div>
        {!adminExists && (
          <div className="mb-4 rounded-md border border-warn/40 bg-warn-soft p-3 text-xs text-warn">
            Henüz yönetici hesabı yok. Sunucuda şu komutu çalıştırın:<br />
            <code className="mt-1 block text-fg">docker compose exec app python -m app.cli create-admin</code>
          </div>
        )}
        <div className="space-y-3">
          <Field label="Kullanıcı adı"><input className={inputCls} value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" required /></Field>
          <Field label="Parola"><input className={inputCls} type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" required /></Field>
          <ErrorBox error={err} />
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>{busy ? "Giriş yapılıyor…" : "Giriş yap"}</Button>
        </div>
        <p className="mt-4 text-xs text-dim">Kişisel piyasa araştırma ve sanal işlem aracıdır. Gerçek emir göndermez, borsa hesabına bağlanmaz.</p>
      </form>
    </div>
  );
}
