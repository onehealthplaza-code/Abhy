"use client";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorNote, Textarea } from "@/components/ui";
import { api } from "@/lib/api";

type Source = { id: string; type: string; title: string; url: string; text: string; is_sample?: boolean };
type Answer = { mode: "ai" | "passages" | "no_match"; answer: string; sources: Source[]; cited?: string[]; handoff: string | null; needs_human?: boolean };

export function SupportAssistant() {
  const [q, setQ] = useState("");
  const [a, setA] = useState<Answer | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const shown = a ? (a.mode === "ai" ? a.sources.filter((s) => a.cited?.includes(s.id)) : a.sources) : [];
  return (
    <div className="rounded-2xl border border-line bg-white p-6">
      <form onSubmit={async (e) => {
        e.preventDefault(); setErr(null); setBusy(true);
        try { setA(await api<Answer>("/api/store/support/ask", { method: "POST", json: { question: q } })); } catch (x) { setErr(x); } finally { setBusy(false); }
      }} className="space-y-3">
        <label htmlFor="support-q" className="block font-semibold">Ask a question</label>
        <Textarea id="support-q" required minLength={3} maxLength={1000} value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. How do I download my files?" className="min-h-20" />
        <Button type="submit" loading={busy}>Ask</Button>
      </form>
      <ErrorNote error={err} />
      {a && <div className="mt-6 space-y-4" aria-live="polite">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-ink-3">
            {a.mode === "ai" ? "AI-generated answer from our help pages" : a.mode === "passages" ? "From our help centre" : "No match"}</p>
          <p className="mt-1 text-ink">{a.answer}</p>
        </div>
        {shown.length > 0 && <ul className="space-y-3">{shown.map((s) => (
          <li key={s.id} className="rounded-lg bg-paper p-3 text-sm">
            <Link href={s.url} className="font-medium text-brand-700">{s.title}</Link>
            {s.is_sample && <span className="ml-2 text-xs text-amber-800">(sample listing)</span>}
            {a.mode !== "ai" && <p className="mt-1 text-ink-2">{s.text}</p>}
          </li>))}</ul>}
        {(a.handoff || a.needs_human || a.mode === "no_match") && <p className="rounded-lg border border-line p-3 text-sm text-ink-2">
          {a.handoff || "Still need help?"} <Link href="/account#support" className="font-medium text-brand-700">Contact support</Link></p>}
      </div>}
    </div>
  );
}
