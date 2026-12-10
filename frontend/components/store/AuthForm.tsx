"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Session } from "@/lib/types";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { refresh } = useSession();
  const [form, setForm] = useState({ email: "", password: "", full_name: "", country: "", marketing_opt_in: false });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const body = mode === "login" ? { email: form.email, password: form.password } : { ...form, country: form.country || null };
      const s = await api<Session>(`/api/auth/${mode}`, { method: "POST", json: body });
      await refresh();
      const next = new URLSearchParams(location.search).get("next");
      router.push(next && next.startsWith("/") ? next : s.is_staff ? "/admin" : "/account");
    } catch (x) { setErr(x); setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-semibold tracking-tight">{mode === "login" ? "Sign in" : "Create your account"}</h1>
      <p className="mt-2 text-sm text-ink-3">{mode === "login" ? "Access your library, downloads and orders." : "Your purchases are stored securely in your personal library."}</p>
      <form onSubmit={submit} className="mt-8 space-y-4">
        {mode === "register" && <Field label="Full name"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} autoComplete="name" /></Field>}
        <Field label="Email"><Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="email" /></Field>
        <Field label="Password" hint={mode === "register" ? "At least 10 characters." : undefined}>
          <Input type="password" required minLength={mode === "register" ? 10 : 1} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete={mode === "login" ? "current-password" : "new-password"} /></Field>
        {mode === "register" && <>
          <Field label="Country (2-letter code)" hint="Used for tax and regional reporting."><Input maxLength={2} value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value.toUpperCase() })} placeholder="e.g. GB" /></Field>
          <label className="flex items-center gap-2 text-sm text-ink-2"><input type="checkbox" checked={form.marketing_opt_in} onChange={(e) => setForm({ ...form, marketing_opt_in: e.target.checked })} className="accent-brand-600" /> Email me about new products</label>
        </>}
        <ErrorNote error={err} />
        <Button type="submit" size="lg" className="w-full" loading={busy}>{mode === "login" ? "Sign in" : "Create account"}</Button>
      </form>
      <p className="mt-6 text-center text-sm text-ink-3">{mode === "login" ? <>New here? <Link href="/account/register" className="font-medium text-brand-700">Create an account</Link></> :
        <>Already have an account? <Link href="/account/login" className="font-medium text-brand-700">Sign in</Link></>}</p>
    </div>
  );
}
