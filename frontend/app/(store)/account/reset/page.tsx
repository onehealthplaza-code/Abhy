"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, ErrorNote, Field, Input, Notice } from "@/components/ui";
import { api } from "@/lib/api";

export default function ResetPassword() {
  const [token, setToken] = useState("");
  const [pw, setPw] = useState({ a: "", b: "" });
  const [done, setDone] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setToken(new URLSearchParams(location.search).get("token") || ""); }, []);
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-semibold tracking-tight">Choose a new password</h1>
      {done ? <div className="mt-8 space-y-4"><Notice tone="success">Your password was changed and all devices were signed out.</Notice>
        <Link href="/account/login" className="font-medium text-brand-700">Sign in</Link></div> :
        <form className="mt-8 space-y-4" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          if (pw.a !== pw.b) { setErr(new Error("The passwords don't match")); return; }
          setBusy(true);
          try { await api("/api/auth/password/reset", { method: "POST", json: { token, password: pw.a } }); setDone(true); }
          catch (x) { setErr(x); } finally { setBusy(false); }
        }}>
          {!token && <Notice tone="warning">This page needs the link from your reset email.</Notice>}
          <Field label="New password" hint="At least 10 characters."><Input type="password" required minLength={10} value={pw.a} onChange={(e) => setPw({ ...pw, a: e.target.value })} autoComplete="new-password" /></Field>
          <Field label="Repeat new password"><Input type="password" required minLength={10} value={pw.b} onChange={(e) => setPw({ ...pw, b: e.target.value })} autoComplete="new-password" /></Field>
          <ErrorNote error={err} />
          <Button type="submit" size="lg" className="w-full" loading={busy} disabled={!token}>Set new password</Button>
          <p className="text-center text-sm"><Link href="/account/forgot" className="text-brand-700">Request a new link</Link></p>
        </form>}
    </div>
  );
}
