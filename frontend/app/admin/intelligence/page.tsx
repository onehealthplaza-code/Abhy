"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHeader, SampleBadge, Select, StatusBadge, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { date, label } from "@/lib/format";
import { useSession } from "@/lib/session";

type Factor = { label: string; weight: number; invert: boolean };
type Opp = { id: number; title: string; summary: string; workspace: string | null; segment: string; score: number; evidence_type: string; confidence: string;
  sources: { title: string; url: string; published_at: string | null; accessed_at: string; note: string }[]; status: string; is_sample: boolean; product_id: number | null;
  factors: Record<string, { score: number; rationale: string }>;
  breakdown: { factor: string; label: string; raw_score: number; inverted: boolean; weight: number; contribution: number; rationale: string }[] };

export default function Intelligence() {
  const { can } = useSession();
  const router = useRouter();
  const [data, setData] = useState<{ factors: Record<string, Factor>; items: Opp[] } | null>(null);
  const [filter, setFilter] = useState({ status: "open", evidence_type: "" });
  const [open, setOpen] = useState<number | null>(null);
  const [form, setForm] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const q = new URLSearchParams(Object.entries(filter).filter(([, v]) => v));
    api<typeof data>(`/api/admin/opportunities?${q}`).then(setData).catch(setErr);
  }, [filter]);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <PageHeader title="Market Intelligence" subtitle="Opportunities scored on eight explainable factors. Verified evidence is kept separate from hypotheses."
        actions={can("intel:write") && <Button onClick={() => setForm(!form)}>Record opportunity</Button>} />
      {form && data && <OppForm factors={data.factors} onDone={() => { setForm(false); load(); }} />}
      <div className="mb-4 flex gap-2">
        <Select className="!w-40" value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })}><option value="">All statuses</option><option value="open">Open</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option></Select>
        <Select className="!w-48" value={filter.evidence_type} onChange={(e) => setFilter({ ...filter, evidence_type: e.target.value })}><option value="">All evidence</option><option value="verified">Verified (sourced)</option><option value="hypothesis">Hypothesis</option></Select>
      </div>
      <ErrorNote error={err} />
      <div className="space-y-3">
        {data?.items.length === 0 && <p className="text-sm text-ink-3">No opportunities match.</p>}
        {data?.items.map((o) => (
          <div key={o.id} className="rounded-xl border border-line bg-white">
            <button onClick={() => setOpen(open === o.id ? null : o.id)} className="flex w-full items-center gap-4 p-4 text-left">
              <div className="grid h-14 w-14 shrink-0 place-items-center rounded-xl bg-brand-50"><span className="num font-display text-xl font-semibold text-brand-700">{Math.round(o.score)}</span></div>
              <div className="flex-1"><p className="font-semibold">{o.title}</p><p className="text-sm text-ink-3">{o.summary}</p></div>
              <div className="flex flex-wrap items-center gap-2">{o.is_sample && <SampleBadge />}
                <Badge tone={o.evidence_type === "verified" ? "green" : "amber"}>{o.evidence_type === "verified" ? "Verified data" : "AI/staff hypothesis"}</Badge>
                <Badge>{o.confidence} confidence</Badge><StatusBadge status={o.status} /></div>
            </button>
            {open === o.id && <div className="grid gap-6 border-t border-line p-5 lg:grid-cols-[3fr_2fr]">
              <div><p className="mb-3 text-sm font-semibold">Score breakdown (0–100)</p>
                <table className="w-full text-sm"><thead><tr className="text-left text-xs text-ink-3"><th className="py-1">Factor</th><th>Raw</th><th>Weight</th><th>Points</th></tr></thead>
                  <tbody>{o.breakdown.map((b) => <tr key={b.factor} className="border-t border-line align-top"><td className="py-2 pr-3"><p>{b.label}{b.inverted && <span className="text-xs text-ink-3"> (lower is better)</span>}</p>
                    {b.rationale && <p className="text-xs text-ink-3">{b.rationale}</p>}</td><td className="num">{b.raw_score}/10</td><td className="num">{Math.round(b.weight * 100)}%</td>
                    <td className="num w-36"><div className="flex items-center gap-2"><div className="h-1.5 flex-1 rounded-full bg-paper"><div className="h-1.5 rounded-full bg-series-1" style={{ width: `${(b.contribution / (b.weight * 100)) * 100}%` }} /></div>{b.contribution.toFixed(1)}</div></td></tr>)}</tbody></table>
              </div>
              <div><p className="mb-3 text-sm font-semibold">Sources</p>
                {o.sources.length === 0 ? <p className="text-sm text-amber-800">No sources cited. Treat this as an unverified hypothesis.</p> :
                  <ul className="space-y-2 text-sm">{o.sources.map((s, i) => <li key={i}><a href={s.url} target="_blank" rel="noreferrer noopener" className="font-medium text-brand-700 hover:underline">{s.title}</a>
                    <p className="text-xs text-ink-3">Published {s.published_at ? date(s.published_at) : "undated"} · accessed {date(s.accessed_at)}</p>{s.note && <p className="text-xs text-ink-2">{s.note}</p>}</li>)}</ul>}
                <p className="mt-4 text-sm text-ink-3">Segment: {o.segment || "—"} · Type: {o.workspace ? label(o.workspace) : "—"}</p>
                {o.status === "open" && <div className="mt-4 flex gap-2">
                  {can("products:write") && <Button size="sm" onClick={async () => { try { const r = await api<{ product_id: number }>(`/api/admin/opportunities/${o.id}/convert`, { method: "POST" }); router.push(`/admin/factory/${r.product_id}`); } catch (e) { setErr(e); } }}>Send to Product Factory</Button>}
                  {can("intel:write") && <Button size="sm" variant="ghost" onClick={async () => { await api(`/api/admin/opportunities/${o.id}/reject`, { method: "POST" }); load(); }}>Reject</Button>}
                </div>}
                {o.product_id && <a href={`/admin/factory/${o.product_id}`} className="mt-3 inline-block text-sm text-brand-700">Open product →</a>}
              </div>
            </div>}
          </div>))}
      </div>
    </>
  );
}

function OppForm({ factors, onDone }: { factors: Record<string, Factor>; onDone: () => void }) {
  const [f, setF] = useState({ title: "", summary: "", workspace: "books", segment: "", evidence_type: "hypothesis" });
  const [scores, setScores] = useState<Record<string, { score: number; rationale: string }>>(Object.fromEntries(Object.keys(factors).map((k) => [k, { score: 5, rationale: "" }])));
  const [sources, setSources] = useState<{ title: string; url: string; published_at: string; note: string }[]>([]);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Card className="mb-6" title="Record an opportunity"><form className="space-y-5" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      try { await api("/api/admin/opportunities", { method: "POST", json: { ...f, factors: scores, sources: sources.map((s) => ({ ...s, published_at: s.published_at || null })) } }); onDone(); }
      catch (x) { setErr(x); }
    }}>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Opportunity"><Input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Customer segment"><Input value={f.segment} onChange={(e) => setF({ ...f, segment: e.target.value })} /></Field>
        <Field label="Summary & customer pain points"><Textarea value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></Field>
        <div className="space-y-4">
          <Field label="Product type"><Select value={f.workspace} onChange={(e) => setF({ ...f, workspace: e.target.value })}>{["books", "business_toolkits", "financial_templates", "research_reports", "courses", "presentations", "creative_assets", "software"].map((w) => <option key={w} value={w}>{label(w)}</option>)}</Select></Field>
          <Field label="Evidence" hint="'Verified' requires at least one cited, dated source."><Select value={f.evidence_type} onChange={(e) => setF({ ...f, evidence_type: e.target.value })}><option value="hypothesis">Hypothesis</option><option value="verified">Verified</option></Select></Field>
        </div>
      </div>
      <div className="grid gap-3 md:grid-cols-2">{Object.entries(factors).map(([k, meta]) => (
        <div key={k} className="rounded-lg border border-line p-3">
          <div className="flex items-center justify-between text-sm"><span className="font-medium">{meta.label}{meta.invert && <span className="text-xs font-normal text-ink-3"> · lower is better</span>}</span><span className="num">{scores[k].score}/10</span></div>
          <input type="range" min={0} max={10} value={scores[k].score} onChange={(e) => setScores({ ...scores, [k]: { ...scores[k], score: Number(e.target.value) } })} className="w-full accent-brand-600" aria-label={meta.label} />
          <Input placeholder="Rationale / evidence" value={scores[k].rationale} onChange={(e) => setScores({ ...scores, [k]: { ...scores[k], rationale: e.target.value } })} className="!h-8" />
        </div>))}</div>
      <div><p className="mb-2 text-sm font-medium">Sources</p>
        {sources.map((s, i) => <div key={i} className="mb-2 grid gap-2 md:grid-cols-[1fr_1fr_160px_auto]">
          <Input placeholder="Title" value={s.title} onChange={(e) => setSources(sources.map((x, j) => j === i ? { ...x, title: e.target.value } : x))} />
          <Input placeholder="https://…" value={s.url} onChange={(e) => setSources(sources.map((x, j) => j === i ? { ...x, url: e.target.value } : x))} />
          <Input type="date" value={s.published_at} onChange={(e) => setSources(sources.map((x, j) => j === i ? { ...x, published_at: e.target.value } : x))} aria-label="Publication date" />
          <Button type="button" variant="ghost" onClick={() => setSources(sources.filter((_, j) => j !== i))}>Remove</Button></div>)}
        <Button type="button" size="sm" variant="secondary" onClick={() => setSources([...sources, { title: "", url: "", published_at: "", note: "" }])}>Add source</Button></div>
      <ErrorNote error={err} /><Button type="submit">Save & score</Button>
    </form></Card>
  );
}
