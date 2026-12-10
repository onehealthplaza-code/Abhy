"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Input, Notice, PageHeader, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import { useSession } from "@/lib/session";

type Agent = { key: string; name: string; objective: string; data_sources: string[]; permissions: string[]; requires_approval: boolean; monthly_budget_cents: number;
  max_runs_per_day: number; enabled: boolean; runs: number; total_cost_microusd: number; month_cost_microusd: number };
type Run = { id: number; agent_key: string; product_id: number | null; task: string; status: string; error: string; model: string | null; tokens_in: number; tokens_out: number; cost_microusd: number; duration_ms: number; created_at: string };
const usd = (micro: number) => `$${(micro / 1e6).toFixed(micro < 1e6 ? 4 : 2)}`;

export default function Agents() {
  const { can } = useSession();
  const [data, setData] = useState<{ provider: { configured: boolean; provider: string | null; model: string | null }; agents: Agent[] } | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => { api<typeof data>("/api/admin/agents").then(setData).catch(setErr); api<Run[]>("/api/admin/agent-runs?limit=50").then(setRuns).catch(setErr); }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <PageHeader title="AI Agent Orchestration" subtitle="Twelve specialised agents with objectives, authorised data, permissions, budgets, run limits and human approval policies." />
      {data && !data.provider.configured && <div className="mb-5"><Notice tone="warning">No AI provider is configured. Set <code>OPENAI_API_KEY</code> (and optionally <code>OPENAI_MODEL</code>) on the API server. Until then, agent runs are refused and logged as blocked — no output is ever simulated.</Notice></div>}
      <ErrorNote error={err} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{data?.agents.map((a) => <AgentCard key={a.key} a={a} canConfigure={can("agents:configure")} onDone={load} />)}</div>
      <Card className="mt-6" title="Execution log">
        <Table head={["Run", "Agent", "Task", "Product", "Status", "Model", "Tokens", "Cost", "Time"]} empty={!runs.length}>
          {runs.map((r) => <tr key={r.id} title={r.error}><td className="px-3 py-2">#{r.id}</td><td className="px-3 py-2">{label(r.agent_key)}</td><td className="px-3 py-2">{label(r.task)}</td>
            <td className="px-3 py-2">{r.product_id ? <a className="text-brand-700" href={`/admin/factory/${r.product_id}`}>#{r.product_id}</a> : "—"}</td><td className="px-3 py-2"><StatusBadge status={r.status} /></td>
            <td className="px-3 py-2 text-ink-3">{r.model || "—"}</td><td className="num px-3 py-2">{(r.tokens_in + r.tokens_out).toLocaleString()}</td><td className="num px-3 py-2">{usd(r.cost_microusd)}</td><td className="px-3 py-2 text-ink-3">{dateTime(r.created_at)}</td></tr>)}
        </Table>
      </Card>
    </>
  );
}

function AgentCard({ a, canConfigure, onDone }: { a: Agent; canConfigure: boolean; onDone: () => void }) {
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ enabled: a.enabled, monthly_budget: a.monthly_budget_cents / 100, max_runs_per_day: a.max_runs_per_day, requires_approval: a.requires_approval });
  const [err, setErr] = useState<unknown>(null);
  const used = a.monthly_budget_cents ? (a.month_cost_microusd / 1e4 / a.monthly_budget_cents) * 100 : 0;
  return (
    <Card title={<span className="flex items-center gap-2">{a.name}{!a.enabled && <Badge>disabled</Badge>}</span>} action={canConfigure && <button className="text-xs text-brand-700" onClick={() => setEdit(!edit)}>{edit ? "Close" : "Configure"}</button>}>
      <p className="text-sm text-ink-2">{a.objective}</p>
      <div className="mt-3 flex flex-wrap gap-1">{a.permissions.map((p) => <Badge key={p} tone="blue">{p}</Badge>)}</div>
      <p className="mt-2 text-xs text-ink-3">Data: {a.data_sources.join("; ")}</p>
      <div className="mt-3 text-xs"><div className="mb-1 flex justify-between text-ink-3"><span>Month spend {usd(a.month_cost_microusd)} of ${(a.monthly_budget_cents / 100).toFixed(0)}</span><span>{a.runs} runs total</span></div>
        <div className="h-1.5 rounded-full bg-paper"><div className={`h-1.5 rounded-full ${used >= 80 ? "bg-amber-500" : "bg-series-1"}`} style={{ width: `${Math.min(100, used)}%` }} /></div></div>
      <p className="mt-2 text-xs text-ink-3">{a.requires_approval ? "Human approval required before output is used" : "Advisory output (no changes applied)"} · max {a.max_runs_per_day}/day</p>
      {edit && <form className="mt-4 space-y-2 border-t border-line pt-3 text-sm" onSubmit={async (e) => {
        e.preventDefault(); setErr(null);
        try { await api(`/api/admin/agents/${a.key}`, { method: "PUT", json: { enabled: f.enabled, monthly_budget_cents: Math.round(f.monthly_budget * 100), max_runs_per_day: f.max_runs_per_day, requires_approval: f.requires_approval } }); setEdit(false); onDone(); } catch (x) { setErr(x); }
      }}>
        <label className="flex items-center gap-2"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} className="accent-brand-600" />Enabled</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={f.requires_approval} onChange={(e) => setF({ ...f, requires_approval: e.target.checked })} className="accent-brand-600" />Require human approval</label>
        <label className="block">Monthly budget (USD)<Input type="number" min={0} value={f.monthly_budget} onChange={(e) => setF({ ...f, monthly_budget: Number(e.target.value) })} /></label>
        <label className="block">Max runs per day<Input type="number" min={0} value={f.max_runs_per_day} onChange={(e) => setF({ ...f, max_runs_per_day: Number(e.target.value) })} /></label>
        <ErrorNote error={err} /><Button size="sm" type="submit">Save</Button></form>}
    </Card>
  );
}
