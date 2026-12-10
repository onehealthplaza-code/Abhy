"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHeader, SampleBadge, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import { useSession } from "@/lib/session";

type Row = { id: number; title: string; workspace: string; stage: string; category: string | null; brand: string | null; version: number; updated_at: string; is_sample: boolean; cover_color: string };
const WS_LABEL: Record<string, string> = { books: "A · Books & publications", business_toolkits: "B · Business toolkits", financial_templates: "C · Financial templates",
  research_reports: "D · Research reports", courses: "E · Educational courses", presentations: "F · Presentations & infographics", creative_assets: "G · Creative assets", software: "H · AI software & web tools" };

export default function Factory() {
  const { can } = useSession();
  const router = useRouter();
  const [data, setData] = useState<{ items: Row[]; stages: string[]; workspaces: string[] } | null>(null);
  const [ws, setWs] = useState("");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ title: "", workspace: "books" });
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const p = new URLSearchParams(); if (ws) p.set("workspace", ws); if (q) p.set("q", q);
    api<typeof data>(`/api/admin/products?${p}`).then(setData).catch(setErr);
  }, [ws, q]);
  useEffect(() => { load(); }, [load]);
  const create = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { const p = await api<{ id: number }>("/api/admin/products", { method: "POST", json: form }); router.push(`/admin/factory/${p.id}`); }
    catch (x) { setErr(x); }
  };
  return (
    <>
      <PageHeader title="AI Product Factory" subtitle="Every product moves Idea → Research → Validation → Outline → Production → Design → QC → Approval → Published."
        actions={can("products:write") && <Button onClick={() => setCreating(!creating)}>New product</Button>} />
      {creating && <Card className="mb-6" title="Start a new product"><form onSubmit={create} className="grid gap-4 sm:grid-cols-[1fr_280px_auto] sm:items-end">
        <Field label="Working title"><Input required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Production workspace"><Select value={form.workspace} onChange={(e) => setForm({ ...form, workspace: e.target.value })}>
          {Object.entries(WS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Button type="submit">Create idea</Button></form></Card>}
      <ErrorNote error={err} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select value={ws} onChange={(e) => setWs(e.target.value)} className="!w-72" aria-label="Workspace"><option value="">All workspaces</option>
          {Object.entries(WS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title or tag" className="!w-64" />
      </div>
      {data && (
        <div className="flex gap-4 overflow-x-auto pb-4">
          {data.stages.map((st) => {
            const items = data.items.filter((r) => r.stage === st);
            return (
              <div key={st} className="w-64 shrink-0">
                <div className="mb-2 flex items-center justify-between px-1"><p className="text-xs font-semibold uppercase tracking-wide text-ink-3">{label(st)}</p><span className="num text-xs text-ink-3">{items.length}</span></div>
                <div className="min-h-24 space-y-2 rounded-xl bg-slate-100/70 p-2">
                  {items.map((r) => (
                    <Link key={r.id} href={`/admin/factory/${r.id}`} className="block rounded-lg border border-line bg-white p-3 shadow-sm hover:border-brand-500">
                      <div className="mb-2 h-1 w-10 rounded-full" style={{ background: r.cover_color }} />
                      <p className="text-sm font-medium leading-snug">{r.title}</p>
                      <p className="mt-1 text-xs text-ink-3">{label(r.workspace)}{r.category && ` · ${r.category}`}</p>
                      <div className="mt-2 flex items-center justify-between"><span className="text-[11px] text-ink-3">{dateTime(r.updated_at)}</span>
                        <span className="flex gap-1">{r.is_sample && <SampleBadge />}{r.version > 1 && <Badge>v{r.version}</Badge>}</span></div>
                    </Link>))}
                </div>
              </div>);
          })}
        </div>)}
    </>
  );
}
