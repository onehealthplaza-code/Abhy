"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BarList, ColumnChart } from "@/components/charts";
import { Badge, Button, Card, ErrorNote, Input, PageHeader, Select, Stat, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { compactMoney, label, money, pct } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Category } from "@/lib/types";

type Summary = {
  currency: string; includes_sample_data: boolean; gross_sales_cents: number; net_sales_cents: number; net_revenue_cents: number;
  refunds_cents: number; payment_fees_cents: number; gross_profit_cents: number; gross_margin_pct: number | null;
  operating_expenses_cents: number; operating_profit_cents: number; orders: number; average_order_value_cents: number | null;
  checkout_conversion_pct: number | null; new_customers: number; total_customers: number; ai_usage_tracked_cents: number;
  expenses_by_category_cents: Record<string, number>; unconverted_cents_by_currency: Record<string, number>;
  subscription: { mrr_cents: number; note: string };
  daily: { date: string; net_sales_cents: number }[]; by_country: { country: string; net_sales_cents: number }[];
  by_category: { category: string; gross_cents: number }[];
  by_product: { product_id: number; title: string; units: number; net_cents: number; attributed_cost_cents: number; profit_cents: number }[];
};
type Dash = {
  summary: Summary; previous_period: Record<string, number | null>; today: number; month_to_date: number;
  pipeline: { published: number; in_development: number; awaiting_approval: number; by_stage: Record<string, number> };
  campaigns: { name: string; channel: string; roi_pct: number | null; spend_cents: number; attributed_revenue_cents: number }[];
  ai_costs: { total_microusd: number; by_agent: { agent: string; runs: number; cost_microusd: number }[] };
  alerts: { level: string; message: string }[]; top_opportunities: { id: number; title: string; score: number; evidence_type: string }[];
};

const delta = (cur: number | null, prev: number | null | undefined) => (cur === null || !prev ? null : ((cur - prev) / Math.abs(prev)) * 100);
const iso = (d: Date) => d.toISOString().slice(0, 10);
const levelTone: Record<string, string> = { critical: "red", warning: "amber", action: "blue", info: "gray" };

export default function CommandCenter() {
  const { can } = useSession();
  const today = new Date();
  const [range, setRange] = useState({ start: iso(new Date(today.getTime() - 29 * 864e5)), end: iso(today) });
  const [sample, setSample] = useState(true);
  const [category, setCategory] = useState("");
  const [country, setCountry] = useState("");
  const [cats, setCats] = useState<Category[]>([]);
  const [d, setD] = useState<Dash | null>(null);
  const [err, setErr] = useState<unknown>(null);

  const load = useCallback(async () => {
    setErr(null);
    const q = new URLSearchParams({ start: range.start, end: range.end, include_sample: String(sample) });
    if (category) q.set("category_id", category);
    if (country) q.set("country", country);
    try { setD(await api<Dash>(`/api/admin/dashboard?${q}`)); } catch (e) { setErr(e); }
  }, [range, sample, category, country]);
  useEffect(() => { if (can("dashboard:read")) load(); }, [load, can]);
  useEffect(() => { api<Category[]>("/api/admin/categories").then(setCats).catch(() => {}); }, []);

  if (!can("dashboard:read")) return <PageHeader title="Welcome" subtitle="Use the navigation to open your workspace." />;
  const s = d?.summary;
  const cur = s?.currency || "USD";
  const preset = (days: number) => setRange({ start: iso(new Date(today.getTime() - (days - 1) * 864e5)), end: iso(today) });

  return (
    <>
      <PageHeader title="Executive Command Center" subtitle="Company performance computed from recorded orders, expenses and AI usage." />
      {/* filters: one row above the charts */}
      <div className="mb-6 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-white p-3">
        {[7, 30, 90, 365].map((n) => <Button key={n} size="sm" variant="ghost" onClick={() => preset(n)}>{n === 365 ? "12m" : `${n}d`}</Button>)}
        <Input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} className="!h-8 !w-36" aria-label="Start date" />
        <span className="text-ink-3">→</span>
        <Input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} className="!h-8 !w-36" aria-label="End date" />
        <Select value={category} onChange={(e) => setCategory(e.target.value)} className="!h-8 !w-44" aria-label="Category filter">
          <option value="">All categories</option>{cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
        <Input value={country} onChange={(e) => setCountry(e.target.value.toUpperCase().slice(0, 2))} placeholder="Country" className="!h-8 !w-24" aria-label="Country filter" />
        <label className="ml-auto flex items-center gap-2 text-sm text-ink-2"><input type="checkbox" checked={sample} onChange={(e) => setSample(e.target.checked)} className="accent-brand-600" />Include sample data</label>
      </div>
      <ErrorNote error={err} />
      {s && d && <>
        {s.includes_sample_data && <div className="mb-5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900"><strong>SAMPLE DATA</strong> — these figures include demonstration records and are not actual business results.</div>}
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Stat label="Net revenue" value={money(s.net_revenue_cents, cur)} delta={delta(s.net_revenue_cents, d.previous_period.net_revenue_cents)} />
          <Stat label="Gross sales" value={money(s.gross_sales_cents, cur)} delta={delta(s.gross_sales_cents, d.previous_period.gross_sales_cents)} />
          <Stat label="Paid orders" value={s.orders} delta={delta(s.orders, d.previous_period.orders)} />
          <Stat label="Avg order value" value={money(s.average_order_value_cents, cur)} delta={delta(s.average_order_value_cents, d.previous_period.average_order_value_cents)} />
          <Stat label="Gross profit" value={money(s.gross_profit_cents, cur)} hint={`Margin ${pct(s.gross_margin_pct)}`} />
          <Stat label="Operating profit" value={money(s.operating_profit_cents, cur)} hint={`Opex ${compactMoney(s.operating_expenses_cents, cur)}`} />
          <Stat label="Customers" value={s.total_customers} hint={`${s.new_customers} new in period`} />
          <Stat label="Checkout conversion" value={pct(s.checkout_conversion_pct)} hint="Paid ÷ checkouts started" />
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2" title="Daily net sales" action={<span className="text-xs text-ink-3">Today {money(d.today, cur)} · Month to date {money(d.month_to_date, cur)}</span>}>
            <ColumnChart valueLabel={`Net sales (${cur})`} fmt={(v) => compactMoney(v, cur)}
              data={s.daily.map((x) => ({ label: new Date(x.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }), value: x.net_sales_cents }))} />
          </Card>
          <Card title="Alerts">
            {d.alerts.length === 0 ? <p className="text-sm text-ink-3">No alerts.</p> :
              <ul className="space-y-2.5">{d.alerts.map((a, i) => <li key={i} className="flex gap-2.5 text-sm"><Badge tone={levelTone[a.level]}>{a.level}</Badge><span className="text-ink-2">{a.message}</span></li>)}</ul>}
          </Card>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <Card title="Product pipeline" action={<Link href="/admin/factory" className="text-xs font-medium text-brand-700">Open factory →</Link>}>
            <div className="grid grid-cols-3 gap-3 text-center">
              {[["Published", d.pipeline.published], ["In development", d.pipeline.in_development], ["Awaiting approval", d.pipeline.awaiting_approval]].map(([l, v]) =>
                <div key={l as string} className="rounded-lg bg-paper p-3"><p className="num font-display text-2xl font-semibold">{v}</p><p className="text-xs text-ink-3">{l}</p></div>)}
            </div>
            <ul className="mt-4 space-y-1 text-xs">{Object.entries(d.pipeline.by_stage).filter(([, n]) => n > 0).map(([k, n]) =>
              <li key={k} className="flex justify-between text-ink-2"><span>{label(k)}</span><span className="num">{n}</span></li>)}</ul>
          </Card>
          <Card title="Sales by country"><BarList valueLabel={`Net sales (${cur})`} fmt={(v) => money(v, cur)} data={s.by_country.map((c) => ({ label: c.country, value: c.net_sales_cents }))} /></Card>
          <Card title="Revenue by category"><BarList valueLabel={`Gross (${cur})`} fmt={(v) => money(v, cur)} data={s.by_category.map((c) => ({ label: c.category, value: c.gross_cents }))} /></Card>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2" title="Product profitability" action={<span className="text-xs text-ink-3">Net sales minus attributed production & AI costs</span>}>
            <Table head={["Product", "Units", "Net sales", "Attributed cost", "Profit"]} empty={!s.by_product.length}>
              {s.by_product.slice(0, 10).map((p) => <tr key={p.product_id}><td className="px-3 py-2">{p.title}</td><td className="num px-3 py-2">{p.units}</td>
                <td className="num px-3 py-2">{money(p.net_cents, cur)}</td><td className="num px-3 py-2">{money(p.attributed_cost_cents, cur)}</td>
                <td className={`num px-3 py-2 font-medium ${p.profit_cents < 0 ? "text-red-700" : ""}`}>{money(p.profit_cents, cur)}</td></tr>)}
            </Table>
          </Card>
          <Card title="Cost & recurring revenue">
            <dl className="space-y-2 text-sm">
              {Object.entries(s.expenses_by_category_cents).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-ink-3">{label(k)}</dt><dd className="num">{money(v, cur)}</dd></div>)}
              <div className="flex justify-between"><dt className="text-ink-3">Tracked AI usage</dt><dd className="num">{money(s.ai_usage_tracked_cents, cur)}</dd></div>
              <div className="flex justify-between"><dt className="text-ink-3">Payment fees</dt><dd className="num">{money(s.payment_fees_cents, cur)}</dd></div>
              <div className="flex justify-between"><dt className="text-ink-3">Refunds</dt><dd className="num">{money(s.refunds_cents, cur)}</dd></div>
              <div className="flex justify-between border-t border-line pt-2"><dt className="text-ink-3">Subscription MRR</dt><dd className="num">{money(s.subscription.mrr_cents, cur)}</dd></div>
            </dl>
            <p className="mt-2 text-xs text-ink-3">{s.subscription.note}</p>
            {Object.keys(s.unconverted_cents_by_currency).length > 0 && <p className="mt-2 text-xs text-amber-800">Excluded (no exchange rate): {Object.entries(s.unconverted_cents_by_currency).map(([c, v]) => money(v, c)).join(", ")}</p>}
          </Card>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <Card title="Marketing performance" action={<Link href="/admin/marketing" className="text-xs font-medium text-brand-700">Marketing →</Link>}>
            <Table head={["Campaign", "Channel", "Spend", "Revenue", "ROI"]} empty={!d.campaigns.length}>
              {d.campaigns.map((c) => <tr key={c.name}><td className="px-3 py-2">{c.name}</td><td className="px-3 py-2 capitalize">{c.channel}</td>
                <td className="num px-3 py-2">{money(c.spend_cents, cur)}</td><td className="num px-3 py-2">{money(c.attributed_revenue_cents, cur)}</td><td className="num px-3 py-2">{pct(c.roi_pct)}</td></tr>)}
            </Table>
          </Card>
          <Card title="Top opportunities" action={<Link href="/admin/intelligence" className="text-xs font-medium text-brand-700">Intelligence →</Link>}>
            {d.top_opportunities.length === 0 ? <p className="text-sm text-ink-3">No open opportunities.</p> :
              <ul className="space-y-2">{d.top_opportunities.map((o) => <li key={o.id} className="flex items-center justify-between text-sm">
                <span>{o.title}</span><span className="flex items-center gap-2"><Badge tone={o.evidence_type === "verified" ? "green" : "amber"}>{o.evidence_type}</Badge><span className="num font-semibold">{o.score}</span></span></li>)}</ul>}
            <p className="mt-4 text-xs text-ink-3">AI production cost this period: {money(Math.round(d.ai_costs.total_microusd / 10000), "USD")} across {d.ai_costs.by_agent.reduce((n, a) => n + a.runs, 0)} agent runs.</p>
          </Card>
        </div>

        <Assistant includeSample={sample} />
      </>}
    </>
  );
}

const EXAMPLES = ["Which products generated the highest net profit this month?", "Which countries generate the most revenue?",
  "Which marketing campaigns have the best return?", "How much does it cost to produce each digital product?", "Which products should we develop next?"];

function Assistant({ includeSample }: { includeSample: boolean }) {
  const [q, setQ] = useState("");
  const [history, setHistory] = useState<{ q: string; a: string; sources: string[]; examples?: string[] }[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const ask = async (question: string) => {
    setBusy(true); setErr(null);
    try {
      const r = await api<{ answer: string; sources: string[]; examples?: string[] }>("/api/admin/assistant", { method: "POST", json: { question, include_sample: includeSample } });
      setHistory((h) => [{ q: question, a: r.answer, sources: r.sources, examples: r.examples }, ...h]); setQ("");
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card className="mt-6" title="Executive Assistant" action={<span className="text-xs text-ink-3">Answers are computed from your database — never generated figures</span>}>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim()) ask(q); }}>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about revenue, profit, countries, campaigns, costs or what to build next…" />
        <Button type="submit" loading={busy}>Ask</Button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">{EXAMPLES.map((e) => <button key={e} onClick={() => ask(e)} className="rounded-full border border-line px-3 py-1 text-xs text-ink-2 hover:bg-paper">{e}</button>)}</div>
      <ErrorNote error={err} />
      <div className="mt-5 space-y-4">{history.map((h, i) => (
        <div key={i} className="rounded-lg bg-paper p-4 text-sm">
          <p className="font-medium text-ink">{h.q}</p>
          <p className="mt-2 whitespace-pre-line text-ink-2">{h.a}</p>
          {h.examples && <ul className="mt-2 list-disc pl-5 text-ink-3">{h.examples.map((x) => <li key={x}>{x}</li>)}</ul>}
          {h.sources.length > 0 && <p className="mt-2 text-xs text-ink-3">Data used: {h.sources.join(", ")}</p>}
        </div>))}</div>
    </Card>
  );
}
