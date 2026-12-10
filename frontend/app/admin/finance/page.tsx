"use client";
import { useCallback, useEffect, useState } from "react";
import { ColumnChart } from "@/components/charts";
import { Button, Card, ErrorNote, Field, Input, PageHeader, SampleBadge, Select, Stat, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { compactMoney, date, label, money, pct } from "@/lib/format";
import { useSession } from "@/lib/session";

type S = Record<string, unknown> & { currency: string; includes_sample_data: boolean; daily: { date: string; net_sales_cents: number }[];
  cash_flow_cents: { inflow: number; outflow: number; net: number }; subscription: { mrr_cents: number; arr_cents: number; note: string; active_subscriptions: number; past_due: number; mrr_cancelling_cents: number }; tax_collected_cents: number; unconverted_cents_by_currency: Record<string, number> };
type Exp = { id: number; category: string; description: string; amount_cents: number; currency: string; incurred_on: string; is_forecast: boolean; is_sample: boolean; campaign_code: string | null };
const iso = (d: Date) => d.toISOString().slice(0, 10);

export default function Finance() {
  const { can } = useSession();
  const [range, setRange] = useState({ start: iso(new Date(Date.now() - 29 * 864e5)), end: iso(new Date()) });
  const [sample, setSample] = useState(true);
  const [s, setS] = useState<S | null>(null);
  const [exps, setExps] = useState<Exp[]>([]);
  const [rates, setRates] = useState<{ currency: string; rate_to_base: number; as_of: string; source: string }[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const q = new URLSearchParams({ ...range, include_sample: String(sample) });
    api<S>(`/api/admin/finance?${q}`).then(setS).catch(setErr);
    api<Exp[]>(`/api/admin/expenses?${new URLSearchParams(range)}`).then(setExps).catch(setErr);
    api<typeof rates>("/api/admin/exchange-rates").then(setRates).catch(() => {});
  }, [range, sample]);
  useEffect(() => { load(); }, [load]);
  const n = (k: string) => (s?.[k] as number | null) ?? null;
  const cur = s?.currency || "USD";
  return (
    <>
      <PageHeader title="Finance & Business Intelligence" subtitle="Actual transactions only. Forecasts are tracked separately and never mixed into actuals." />
      <div className="mb-6 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-white p-3">
        <Input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} className="!h-8 !w-36" aria-label="Start" />
        <span className="text-ink-3">→</span><Input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} className="!h-8 !w-36" aria-label="End" />
        <label className="ml-auto flex items-center gap-2 text-sm"><input type="checkbox" checked={sample} onChange={(e) => setSample(e.target.checked)} className="accent-brand-600" />Include sample data</label>
      </div>
      <ErrorNote error={err} />
      {s && <>
        {s.includes_sample_data && <div className="mb-5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900"><strong>SAMPLE DATA</strong> included — not actual results.</div>}
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Stat label="Gross sales" value={money(n("gross_sales_cents"), cur)} /><Stat label="Net sales" value={money(n("net_sales_cents"), cur)} hint={`Discounts ${money(n("discounts_cents"), cur)} · refunds ${money(n("refunds_cents"), cur)}`} />
          <Stat label="Recognised revenue" value={money(n("recognized_revenue_cents"), cur)} hint={`After ${money(n("payment_fees_cents"), cur)} payment fees`} /><Stat label="Gross profit" value={money(n("gross_profit_cents"), cur)} hint={`Margin ${pct(n("gross_margin_pct"))}`} />
          <Stat label="Operating profit" value={money(n("operating_profit_cents"), cur)} /><Stat label="Net cash flow" value={money(s.cash_flow_cents.net, cur)} hint={`In ${compactMoney(s.cash_flow_cents.inflow, cur)} · out ${compactMoney(s.cash_flow_cents.outflow, cur)}`} />
          <Stat label="Customer acquisition cost" value={money(n("customer_acquisition_cost_cents"), cur)} hint="Marketing ÷ new customers" /><Stat label="Return on marketing" value={pct(n("return_on_marketing_pct"))} />
          <Stat label="Avg order value" value={money(n("average_order_value_cents"), cur)} /><Stat label="Checkout conversion" value={pct(n("checkout_conversion_pct"))} />
          <Stat label="MRR / ARR" value={`${money(s.subscription.mrr_cents, cur)} / ${money(s.subscription.arr_cents, cur)}`} hint={`${s.subscription.active_subscriptions} active${s.subscription.past_due ? ` · ${s.subscription.past_due} past due` : ""}${s.subscription.mrr_cancelling_cents ? ` · ${money(s.subscription.mrr_cancelling_cents, cur)} MRR set to cancel` : ""}`} />
          <Stat label="Tax collected" value={money(s.tax_collected_cents, cur)} hint="Held for remittance — not revenue" /><Stat label="Forecast expenses" value={money(n("forecast_expenses_cents"), cur)} hint="Not included in actuals" />
        </div>
        <Card className="mt-6" title="Daily net sales"><ColumnChart valueLabel={`Net sales (${cur})`} fmt={(v) => compactMoney(v, cur)} data={s.daily.map((d) => ({ label: new Date(d.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }), value: d.net_sales_cents }))} /></Card>
      </>}
      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card title="Expenses in period"><Table head={["Date", "Category", "Description", "Amount", ""]} empty={!exps.length}>
          {exps.map((e) => <tr key={e.id}><td className="px-3 py-2 text-ink-3">{date(e.incurred_on)}</td><td className="px-3 py-2">{label(e.category)}</td>
            <td className="px-3 py-2">{e.description}{e.campaign_code && <span className="text-xs text-ink-3"> · {e.campaign_code}</span>}</td><td className="num px-3 py-2">{money(e.amount_cents, e.currency)}</td>
            <td className="px-3 py-2">{e.is_forecast && <span className="text-xs font-medium text-violet-700">FORECAST</span>} {e.is_sample && <SampleBadge />}</td></tr>)}</Table></Card>
        <div className="space-y-6">
          {can("finance:write") && <ExpenseForm onDone={load} />}
          <Card title={`Exchange rates → ${cur}`}>
            <ul className="space-y-1 text-sm">{rates.map((r) => <li key={r.currency + r.as_of} className="flex justify-between"><span>{r.currency} · {date(r.as_of)}</span><span className="num">{r.rate_to_base}</span></li>)}</ul>
            {rates.length > 0 && <p className="mt-2 text-xs text-ink-3">Source recorded with each rate.</p>}
            {can("finance:write") && <RateForm onDone={load} />}
          </Card>
        </div>
      </div>
    </>
  );
}

function ExpenseForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ category: "operating", description: "", amount: "", currency: "USD", incurred_on: iso(new Date()), campaign_code: "", is_forecast: false });
  const [err, setErr] = useState<unknown>(null);
  return <Card title="Record expense"><form className="space-y-3" onSubmit={async (e) => {
    e.preventDefault(); setErr(null);
    try { await api("/api/admin/expenses", { method: "POST", json: { ...f, amount_cents: Math.round(Number(f.amount) * 100), campaign_code: f.campaign_code || null } }); setF({ ...f, description: "", amount: "" }); onDone(); } catch (x) { setErr(x); }
  }}>
    <Field label="Category"><Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{["marketing", "ai_api", "production", "operating", "payment_fees"].map((c) => <option key={c} value={c}>{label(c)}</option>)}</Select></Field>
    <Field label="Description"><Input required value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
    <div className="grid grid-cols-2 gap-3"><Field label="Amount"><Input required type="number" min={0.01} step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
      <Field label="Currency"><Input maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field></div>
    <Field label="Date"><Input type="date" value={f.incurred_on} onChange={(e) => setF({ ...f, incurred_on: e.target.value })} /></Field>
    <Field label="Campaign code (optional)"><Input value={f.campaign_code} onChange={(e) => setF({ ...f, campaign_code: e.target.value.toUpperCase() })} /></Field>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_forecast} onChange={(e) => setF({ ...f, is_forecast: e.target.checked })} className="accent-brand-600" />This is a forecast, not an actual expense</label>
    <ErrorNote error={err} /><Button type="submit" size="sm">Save expense</Button></form></Card>;
}

function RateForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ currency: "", rate_to_base: "", as_of: iso(new Date()), source: "" });
  const [err, setErr] = useState<unknown>(null);
  return <form className="mt-4 space-y-2 border-t border-line pt-4" onSubmit={async (e) => {
    e.preventDefault(); setErr(null);
    try { await api("/api/admin/exchange-rates", { method: "POST", json: { ...f, rate_to_base: Number(f.rate_to_base) } }); setF({ ...f, currency: "", rate_to_base: "", source: "" }); onDone(); } catch (x) { setErr(x); }
  }}>
    <div className="grid grid-cols-3 gap-2"><Input required placeholder="EUR" maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} />
      <Input required type="number" step="0.000001" placeholder="Rate" value={f.rate_to_base} onChange={(e) => setF({ ...f, rate_to_base: e.target.value })} />
      <Input type="date" value={f.as_of} onChange={(e) => setF({ ...f, as_of: e.target.value })} aria-label="As of" /></div>
    <Input required placeholder="Source (e.g. ECB reference rate)" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} />
    <ErrorNote error={err} /><Button type="submit" size="sm" variant="secondary">Add rate</Button></form>;
}
