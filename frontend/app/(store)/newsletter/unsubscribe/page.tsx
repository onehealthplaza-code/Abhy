"use client";
import { useState } from "react";
import { Button, ErrorNote, Notice } from "@/components/ui";
import { api } from "@/lib/api";

export default function Unsubscribe() {
  const [done, setDone] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // An explicit click (not an automatic request on page load) so link scanners in mail systems can't unsubscribe people.
  const go = async () => {
    const q = new URLSearchParams(location.search);
    setErr(null); setBusy(true);
    try { setDone((await api<{ message: string }>("/api/store/newsletter/unsubscribe", { method: "POST", json: { email: q.get("email") || "", sig: q.get("sig") || "" } })).message); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-semibold tracking-tight">Unsubscribe</h1>
      <div className="mt-6 space-y-4">{done ? <Notice tone="success">{done}</Notice> : <>
        <p className="text-sm text-ink-2">Stop receiving newsletters and cart reminders from NEXORA AI. Order receipts and account emails are not affected.</p>
        <ErrorNote error={err} /><Button onClick={go} loading={busy}>Unsubscribe</Button></>}</div>
    </div>
  );
}
