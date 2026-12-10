"use client";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

/** Two-factor authentication (authenticator app) and password change. Used by customers and staff. */
export function SecurityPanel() {
  const { session, refresh } = useSession();
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <MfaCard enabled={!!session?.user.mfa_enabled} codesLeft={session?.user.mfa_recovery_codes_left ?? 0}
        mandatory={!!session?.is_staff && !!session?.mfa_setup_required} onChange={refresh} />
      <PasswordCard />
    </div>
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const text = `NEXORA AI recovery codes (each works once)\n\n${codes.join("\n")}\n`;
  return (
    <div className="space-y-3">
      <Notice tone="warning">Save these recovery codes somewhere safe. Each one lets you sign in once if you lose your phone. They won&apos;t be shown again.</Notice>
      <ul className="grid grid-cols-2 gap-2 rounded-lg bg-paper p-4 font-mono text-sm">{codes.map((c) => <li key={c} className="select-all">{c}</li>)}</ul>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => navigator.clipboard?.writeText(text)}>Copy</Button>
        <Button size="sm" variant="secondary" onClick={() => {
          const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
          a.download = "nexora-recovery-codes.txt"; a.click(); URL.revokeObjectURL(a.href);
        }}>Download</Button>
        <Button size="sm" onClick={onDone}>I&apos;ve saved them</Button>
      </div>
    </div>
  );
}

function MfaCard({ enabled, codesLeft, mandatory, onChange }: { enabled: boolean; codesLeft: number; mandatory: boolean; onChange: () => Promise<void> }) {
  const [codes, setCodes] = useState<string[] | null>(null);
  const [regen, setRegen] = useState("");
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (setup) QRCode.toDataURL(setup.otpauth_uri, { margin: 1, width: 200 }).then(setQr).catch(() => setQr(null)); }, [setup]);

  const start = async () => {
    setErr(null);
    try { setSetup(await api("/api/auth/mfa/setup", { method: "POST" })); } catch (x) { setErr(x); }
  };
  const confirm = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { const r = await api<{ recovery_codes: string[] }>("/api/auth/mfa/enable", { method: "POST", json: { code } }); setCodes(r.recovery_codes); setSetup(null); setCode(""); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const disable = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { await api("/api/auth/mfa/disable", { method: "POST", json: { password: pw, code } }); setPw(""); setCode(""); await onChange(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };

  return (
    <Card title="Two-factor authentication" action={enabled ? <Badge tone="green">On</Badge> : <Badge tone="amber">Off</Badge>}>
      {codes ? <RecoveryCodes codes={codes} onDone={async () => { setCodes(null); await onChange(); }} /> : <>
      {mandatory && !enabled && <Notice tone="warning">Two-factor authentication is required for staff accounts before the Command Center can be used.</Notice>}
      {!enabled && !setup && <>
        <p className="text-sm text-ink-2">Protect your account with a 6-digit code from an authenticator app (for example 1Password, Google Authenticator or Microsoft Authenticator) each time you sign in.</p>
        <Button className="mt-4" onClick={start}>Set up two-factor authentication</Button>
      </>}
      {!enabled && setup && <form onSubmit={confirm} className="space-y-4">
        <p className="text-sm text-ink-2">1. Scan this QR code with your authenticator app.</p>
        {qr ? <img src={qr} alt="QR code for your authenticator app" width={200} height={200} className="rounded-lg border border-line" /> : null}
        <p className="text-xs text-ink-3">Can&apos;t scan? Enter this key manually: <code className="select-all break-all rounded bg-paper px-1.5 py-0.5 font-mono">{setup.secret}</code></p>
        <Field label="2. Enter the 6-digit code it shows"><Input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,8}" required value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        <ErrorNote error={err} />
        <Button type="submit" loading={busy}>Turn on</Button>
        <p className="text-xs text-ink-3">Turning it on signs you out of your other devices.</p>
      </form>}
      {enabled && <>
        <p className="text-sm text-ink-2">You&apos;ll be asked for a code from your authenticator app each time you sign in.</p>
        <p className={`mt-2 text-sm ${codesLeft <= 3 ? "text-amber-800" : "text-ink-3"}`}>Recovery codes left: {codesLeft}</p>
        <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          try { setCodes((await api<{ recovery_codes: string[] }>("/api/auth/mfa/recovery-codes", { method: "POST", json: { code: regen } })).recovery_codes); setRegen(""); }
          catch (x) { setErr(x); }
        }}>
          <label className="text-sm"><span className="mb-1 block text-ink-2">New recovery codes (current app code)</span>
            <Input className="!w-40" inputMode="numeric" autoComplete="one-time-code" required value={regen} onChange={(e) => setRegen(e.target.value)} /></label>
          <Button size="sm" variant="secondary" type="submit">Generate new codes</Button>
        </form>
        {<form onSubmit={disable} className="mt-4 space-y-3 border-t border-line pt-4">
          <p className="text-sm font-medium">Turn off</p>
          <Field label="Password"><Input type="password" required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" /></Field>
          <Field label="Current code"><Input inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(e) => setCode(e.target.value)} /></Field>
          <ErrorNote error={err} />
          <Button type="submit" variant="secondary" loading={busy}>Turn off two-factor authentication</Button>
        </form>}
      </>}
      {!setup && !enabled && <ErrorNote error={err} />}
      </>}
    </Card>
  );
}

function PasswordCard() {
  const { refresh } = useSession();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <Card title="Change password">
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault(); setErr(null); setOk(false);
        if (f.new_password !== f.confirm) { setErr(new Error("The new passwords don't match")); return; }
        setBusy(true);
        try { await api("/api/auth/password/change", { method: "POST", json: { current_password: f.current_password, new_password: f.new_password } }); setOk(true); setF({ current_password: "", new_password: "", confirm: "" }); await refresh(); }
        catch (x) { setErr(x); } finally { setBusy(false); }
      }}>
        <Field label="Current password"><Input type="password" required value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} autoComplete="current-password" /></Field>
        <Field label="New password" hint="At least 10 characters."><Input type="password" required minLength={10} value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} autoComplete="new-password" /></Field>
        <Field label="Repeat new password"><Input type="password" required minLength={10} value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} autoComplete="new-password" /></Field>
        <ErrorNote error={err} />{ok && <Notice tone="success">Password changed. Other devices have been signed out.</Notice>}
        <Button type="submit" loading={busy}>Change password</Button>
      </form>
    </Card>
  );
}
