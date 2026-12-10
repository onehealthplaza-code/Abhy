"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorNote, Field, Input, Notice } from "@/components/ui";
import { api } from "@/lib/api";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-semibold tracking-tight">Reset your password</h1>
      <p className="mt-2 text-sm text-ink-3">Enter your account email and we&apos;ll send you a single-use reset link.</p>
      {msg ? <div className="mt-8"><Notice tone="success">{msg}</Notice></div> :
        <form className="mt-8 space-y-4" onSubmit={async (e) => {
          e.preventDefault(); setErr(null); setBusy(true);
          try { setMsg((await api<{ message: string }>("/api/auth/password/forgot", { method: "POST", json: { email } })).message); }
          catch (x) { setErr(x); } finally { setBusy(false); }
        }}>
          <Field label="Email"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></Field>
          <ErrorNote error={err} />
          <Button type="submit" size="lg" className="w-full" loading={busy}>Send reset link</Button>
        </form>}
      <p className="mt-6 text-center text-sm"><Link href="/account/login" className="text-brand-700">Back to sign in</Link></p>
    </div>
  );
}
